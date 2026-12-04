# Cyrenza Deals Product Composition

**Status:** Authoritative transaction-first product and frontend contract  
**Scope:** Product composition and interaction boundaries, not visual design

## The resolved product

`Deals` is the place where a CRE firm holds a live transaction or capital
matter and the bounded professional work required to move it forward.

A Deal is not a task board, an assignment, an Analysis model, a data room or a
Decision package. Those are related but distinct objects:

```text
Deal type
  = the CRE transaction or capital matter

Professional assignment type
  = the bounded work a professional asked Cyrenza to produce

Subject type
  = the Deal, Property/Properties, leases or documents the work concerns

Decision-gate type
  = the human authority event that allows, conditions, returns or stops work
```

The separation follows actual professional instruction and governance. RICS
guidance requires the service, end purpose, scope, limitations, assumptions,
responsible professional and deliverable to be clear for an assignment. Public
institutional real-estate disclosures show that preliminary and final Decision
gates are distinct from the diligence and work used to support them.

Sources:

- [RICS — Setting up your initial agreement with clients](https://www.rics.org/profession-standards/rics-standards-and-guidance/conduct-competence/client-relationships-and-handling-data/setting-up-your-initial-agreement-with-clients)
- [RICS — Terms-of-engagement framework](https://www.rics.org/profession-standards/rics-standards-and-guidance/conduct-competence/client-relationships-and-handling-data/crhd-appendices)
- [Brookfield SEC filing — transaction review and approval](https://www.sec.gov/Archives/edgar/data/1713407/000171340726000036/brookfieldreitposam-april2.htm)
- [Ascentris Form ADV — preliminary and final investment approval](https://reports.adviserinfo.sec.gov/crs/crs_154814.pdf)

## Multi-Property Deals without a Portfolio product

One Deal may concern no confirmed Property yet, one Property, or several
Properties. The backend stores typed links from the Deal to every participating
Property and may designate one as the primary Property for naming, headline
context and compatibility.

Roles are:

- `primary`
- `included_asset`
- `collateral`
- `related`

Several Properties in a Deal do not automatically become a reusable Portfolio.
They are a transaction-specific Property group. A Portfolio should become a
separate product object only when Cyrenza has persistent portfolio-level work
that exists independently of one Deal. Public CRE investment disclosures also
show one investment being analysed through separate collateral-property cash
flows and valuations, so a single Deal cannot be reduced to one Property.

Source: [SEC filing — separate analysis for each collateral Property](https://www.sec.gov/Archives/edgar/data/1330969/000119312506253487/ds11.htm)

## The Deal experience

The frontend should no longer encode the backend chain as four permanent tabs.

The authoritative Deal composition is:

```text
Deal
├── Position and professional work          landing destination
├── Work / {professional_work_id}           native work surface
├── Deal Room                               governed source evidence
└── Decisions / {decision_package_id}       human authority gates
```

### 1. Deal landing

The Deal landing answers:

- What is this Deal and which Properties does it concern?
- What is the live professional position?
- What material evidence or risk needs attention?
- What professional work is scoped, active, in review or complete?
- Which Decision gates exist and what authority state are they in?
- What is the next meaningful action?

`Deal Brief` survives as the backend-composed position read model. It is not a
separate piece of work and does not need to remain a permanent user-facing tab
called Brief.

### 2. Professional work

The central unit of interaction is one named CRE instruction, for example:

- Current-Effective Lease Review
- Rent Roll Review
- T-12 and NOI Normalisation
- Lender Comparison
- Acquisition Analysis
- Credit Analysis
- Technical Diligence Review
- Final IC Materials

Every instruction preserves:

- assignment type;
- subject type and exact subject records;
- title and end purpose;
- instructions, scope and exclusions;
- expected outputs;
- owner, cut-off and due date;
- status and immutable scope revisions; and
- the native Tabular Reviews, Analysis runs, diligence findings and deliverable
  versions that fulfil it.

Opening the work opens the returned `natural_surface`:

- `tabular`
- `analysis`
- `diligence`
- `deliverable`

The frontend must not infer this from the title.

Native component lifecycles advance the assignment state authoritatively. For
example, opening a Tabular Review moves its work into progress, producing a
deliverable moves it into review, an accepted deliverable completes it, and a
returned deliverable reopens it. The frontend displays this state; it does not
reconstruct it from component records.

### 3. Deal Room

Deal Room has one unambiguous meaning: the Deal's governed evidence.

It owns:

- Deal-linked files and source folders;
- preserved imported data-room structure;
- document versions and primary-source designation;
- CRE document classification;
- extraction and source-review state;
- missing evidence and unreadable evidence; and
- links from evidence to Properties, leases, work and Decisions.

Deal Room does not own professional assignments or deterministic Analysis.
Vault remains the canonical physical file system; Deal Room is the filtered,
transaction-specific evidence context over Vault.

### 4. Decisions

Decisions are human authority gates, not work tabs and not AI outputs.

One Deal may contain screening, diligence authorization, preliminary approval,
re-trade, policy-exception, final, closing or other firm-defined gates. The
backend resolves the permitted decision-makers and required checkpoints from
the effective Firm Decision Authority Policy.

A Decision gate can be supported by selected evidence, accepted professional
deliverables and, when required, approved Analysis. The fact that Analysis is
available does not make it mandatory for every gate.

## Where Tabular lives

Tabular is not a module beside Deals and it is not a Vault feature.

It is one native work surface opened by a professional assignment inside a
Deal:

```text
Deal
→ Professional work
→ Current-Effective Lease Review
→ Tabular Review
```

A Deal can have several Tabular Reviews because each Review represents one
bounded professional purpose. One grid cannot honestly represent lease review,
lender comparison, development draw review and acquisition red flags at the
same time.

Native authoritative Deal schedules and flexible Tabular Reviews remain
distinct. Approved native schedules can feed deterministic Analysis. Flexible
Tabular findings affect authoritative Deal state only through deliberate,
governed promotion.

## Assistant context and persistence

Conversation carries the user's instruction. It is not the system of record
for the work. The application sends a validated context stack with each turn:

```text
Firm
→ Workspace
→ Deal
→ Professional Work
→ native surface and component
→ current selection, when present
```

The frontend never asks the model to infer these identifiers from prose. When
the user is at Deal Position it sends the Deal and explicitly clears any
narrower work focus. When the user is inside named Professional Work it sends:

- `deal_id`;
- `professional_work_id`;
- the backend-returned `natural_surface`;
- the open native component, when one exists; and
- the current row, column, cell, issue, version or source selection, when the
  instruction concerns a selection.

The backend verifies that the complete chain belongs to the authenticated
firm, workspace and Deal. The current focus is preserved on the conversation
so re-opening history restores the context. The professional result persists
through Professional Work and its native components even if the conversation
is closed.

Personal working preferences are a separate controlled layer. They may affect
units, response detail, citation presentation and explicit output conventions.
They never become Deal facts, underwriting assumptions, Firm Standards or
Firm learning. Users can inspect, change, disable or reset them.

Durable processing may continue after navigation or disconnection. That does
not create visible autonomous agents or a generic task system. Professional
Work remains the handoff boundary and exposes its owner, reviewer, material
attention reason, next professional action and the person currently expected
to act.

## Frontend routes

The frontend may implement these durable routes without committing to any
particular visual design:

```text
/deals
/deals/new
/deals/:dealId
/deals/:dealId/work/:professionalWorkId
/deals/:dealId/room
/deals/:dealId/decisions
/deals/:dealId/decisions/:decisionPackageId
```

There is no permanent standalone Analysis destination and no permanent
standalone Tabular destination. Both are native surfaces under professional
work.

## Firm learning and Firm Standards

Firm Intelligence has three product families:

```text
Firm Standards
Deal Precedent
Performance Learning
```

A Deal decision may create Precedent. Actual results and professional
corrections may create Performance Learning. Neither silently changes Firm
Standards.

The governed path is:

```text
Deal Precedent / Underwriting Precedent / Outcome / Production Correction
→ Standard candidate with immutable source snapshot
→ authorized human review
→ approved candidate
→ new draft Firm Standard version
→ deliberate activation
→ effective, versioned Firm Standard
```

Decision-authority rules cannot be promoted from observed experience. They
must be directly authored and approved because observed behaviour is not proof
of delegated authority.

## Frontend implementation boundary

The frontend builds the environments that expose these contracts. It does not:

- invent work from unrelated records;
- infer Property scope from filenames;
- treat an Analysis run as an assignment;
- treat a Decision gate as professional work;
- calculate Deal readiness or policy status;
- auto-promote learning into Standards; or
- add another top-level Cyrenza core.

The frontend must consume the backend's named assignments, subjects, native
surface, components, Decision gates, capabilities and candidate-promotion
state. Visual design remains a separate product-design responsibility.
