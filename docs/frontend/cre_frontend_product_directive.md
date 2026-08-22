# Cyrenza CRE Frontend Product Directive

**Status:** Superseded — do not continue building the fixed
`Brief / Deal Room / Analysis / Decision` shell from this directive. See
[`Cyrenza Deals Product Composition`](../product/deals_product_composition_2026-08-22.md).
**Audience:** Product, design, frontend, and backend teams
**Scope:** Authenticated Cyrenza application

This directive records the previous UI/UX model for audit purposes.
The operating model defines the Deal, evidence, underwriting, decision, and
firm-intelligence depth underneath the interface. This directive defines how
users experience that depth without carrying its complexity.

## 1. Product Rule

Cyrenza is a modern, minimal work platform for commercial real estate firms and
professionals.

The product has four areas:

1. **Home**
2. **Deals**
3. **Vault**
4. **Firm Intelligence**

There is one assistant across the entire platform: **Cyrenza**.

Do not add more top-level product areas. Do not expose internal agents, skills,
workflows, extraction systems, artifact systems, or provenance systems as
separate products.

The platform is technically and commercially sophisticated underneath. It must
remain simple to understand and use. Simplicity means fewer controls and less
manual handling; it does not mean removing CRE substance.

## 2. The Product Model

Each area has one job:

| Area | Job |
|---|---|
| Home | Start, direct, and continue CRE work |
| Deals | Execute and govern a property transaction or financing request |
| Vault | Preserve and verify source evidence |
| Firm Intelligence | Retain approved firm judgment, precedent, and outcomes |

The boundaries are strict:

- Home is the command point.
- Deals are the workspaces.
- Vault is the source of truth.
- Firm Intelligence is institutional memory.
- Cyrenza connects all four.

The screen model is deliberately smaller than the domain model. Deep lease,
financial, diligence, underwriting, and decision intelligence appears in the
current Deal context through progressive disclosure. It does not create more
top-level navigation.

## 3. Cyrenza, the Assistant

The customer-facing name of the assistant should be **Cyrenza**.

Use language such as:

- Ask Cyrenza
- Cyrenza is reviewing this deal
- Continue with Cyrenza
- Open Cyrenza

Do not introduce a separate human name, mascot, personality system, or visible
agent selector.

### What Cyrenza does

Cyrenza can:

- Answer general CRE questions.
- Find a deal, document, prior decision, or output.
- Start a deal.
- Upload or attach documents.
- Explain the current screen.
- Work with selected files, rows, or cells.
- Start an analysis.
- Suggest and perform general actions.
- Take the user to the resulting work.

Cyrenza is available in two places:

1. As the main experience on Home.
2. As one collapsible assistant panel everywhere else.

There is only one Cyrenza experience. Home and the side panel use the same
conversation, context, and backend assistant.

## 4. Home

Home is the first touchpoint and should remain extremely simple.

The main visual element is the `Ask Cyrenza` composer.

Users can reference or attach:

- A deal
- Vault files or folders
- Firm Intelligence

Examples:

- `Screen this OM.`
- `Create an acquisition Deal from this package.`
- `Tie the rent roll to the current-effective leases.`
- `Rebuild NOI from the T-12.`
- `Size senior debt to 1.30x DSCR.`
- `Show lease rollover in the first five years.`
- `What is still blocking committee?`
- `How have we treated office vacancy above 20% before?`

Home may show two compact lists below the composer:

- Continue working
- Needs your attention

Do not turn Home into a dashboard. No chart wall, KPI card grid, news feed,
daily brief, or separate workflow launcher.

Home initiates and navigates work. The durable work itself lives in Deals,
Vault, or Firm Intelligence.

If the user uploads an OM or Deal package, Cyrenza identifies the property,
Deal type, asset class, location, price, area/units, occupancy, headline rent
and lease information, historical NOI, proposed capital structure, missing
inputs, and potential inconsistencies. It then proposes a Deal. It does not
stop at a generic document summary.

## 5. Deals

Deals hold all active CRE work.

### Deals list

The Deals screen is one clean table with search and basic filters.

Initial columns:

- Deal/property
- Location
- Asset type
- Stage
- Owner
- Headline metric
- Open items
- Last updated

The primary action is `New deal`.

Do not use a card gallery. Do not show every available metric by default.

### Deal creation

Deal intake is upload-first and conversation-first. The `New deal` action opens
one calm intake surface:

```text
Create a Deal

[ Drop an OM, rent roll, email, or Deal package ]

or

[ Describe the opportunity to Cyrenza ]

Enter manually
```

Cyrenza classifies the submitted evidence, extracts known Deal and property
facts, and presents one compact confirmation before creation. The user does not
retype facts already supported by the documents.

The manual fallback asks only for Deal name, Deal type, existing/new property,
asset class, market, currency, target price when known, and Deal owner. Stage
defaults to `Intake` and status defaults to `Active`. Additional fields remain
behind `More details`.

Property and Deal remain distinct. A property is the enduring physical asset;
an acquisition, refinance, asset review, and disposition are separate Deals
over its lifecycle.

### Deal workspace

A Deal has four views:

1. **Deal Brief**
2. **Deal Room**
3. **Underwriting**
4. **Decision**

The persistent header contains the Deal/property name, transaction and asset
type, location, stage, one or two headline values, blocking-issue count,
`Files`, and `Ask Cyrenza`. Do not repeat a full Deal summary above every view.

#### Deal Brief

Deal Brief is an automatically maintained investment or credit snapshot. It
answers five questions: what is the opportunity, what is known, what is missing
or conflicting, what does the underwriting say, and what should happen next.

- Key property and transaction facts appropriate to the Deal and asset class
- Concise investment, credit, development, disposition, or asset-strategy case
- Current stage and evidence readiness
- Headline underwriting metrics
- Material risks and blocking issues
- No more than three next actions
- Final decision when one exists

Keep this concise. It is a summary, not a second dashboard.

#### Deal Room

Deal Room is the CRE evidence workbench. It combines Deal-linked source files,
structured extracted data, reconciliation, missing evidence, and diligence
issues. Its compact view switcher adapts to the Deal and asset class.

For office, retail, industrial, logistics, and mixed-use, it ordinarily shows:

- Sources
- Rent roll
- Operating statement / T-12
- Current-effective leases
- Issues

Other asset classes replace those views with their native operating data: unit
mix and collections for multifamily; keys, ADR, occupancy, and RevPAR for
hospitality; unit/rate data for self-storage; programme, construction budget,
draws, absorption, and approvals for development; or capacity, power,
contracts, and utilisation for data centres.

The selected table and its exact source evidence form one working surface.
Files remain in Vault and are never duplicated. `Files` opens the Deal-filtered
Vault drawer from any Deal view.

#### Underwriting

Underwriting presents the Deal economics, assumptions, scenarios, and
deterministic model. It is purpose-built for the transaction:

- acquisitions use price, rebuilt NOI, cap rates, returns, leverage, sources
  and uses, and sensitivities;
- credit and refinance use LTV, DSCR, debt yield, amortisation, covenants,
  refinance exposure, proceeds, and the binding sizing constraint;
- development uses total cost, unitised cost, yield on cost, draws,
  contingency, cost-to-complete, lease-up, stabilisation, and development
  returns; and
- disposition uses pricing, unitised values, selling costs, debt repayment,
  net proceeds, realised returns, and underwriting-to-outcome variance.

The default scenario control is `Base | Downside | Upside`. Do not build an
unrestricted scenario manager or Excel clone. Users can open or download the
live XLSX model.

Every material input visibly distinguishes source fact, firm assumption, user
assumption, calculation, and unresolved exception. Selecting a value reveals
its basis, evidence, precedent, change history, and approval state.

#### Decision

Decision presents what a senior reviewer or committee needs to approve and
preserves the resulting human judgment. It contains:

- recommendation and current Deal economics;
- approved underwriting and material assumptions;
- material risks, mitigants, and accepted unresolved issues;
- approval checkpoints and conditions;
- IC, credit, refinance, development, disposition, or asset-strategy package;
- final decision, rationale, date, decision-maker, and evidence; and
- the professional XLSX, DOCX, or PDF outputs and their versions.

Final actions are explicit: `Approve`, `Approve with conditions`, `Decline`, or
`Return for revision`. The AI cannot make the final investment or credit
decision. Artifacts are called **Outputs** in the user interface; `Artifact`
remains an internal technical term.

## 6. Where the Tabular Product Sits

The Tabular product sits in **Deals > Deal Room > Tabular**.

A Deal may own several saved **Tabular Reviews**. Each Review is one grid with
one named professional purpose: current-effective lease review, lender
comparison, acquisition red flags, bid comparison, development draw review, or
another deliberate CRE task. Deal Room also owns the native CRE schedules such
as rent roll, leases, operating statement, development budget, lender terms,
bids, draws, reconciliation, and diligence.

Underwriting may use a table-shaped visual foundation, but it remains the
separate deterministic **Analysis** environment. It is not where configurable
Tabular Reviews live.

Tabular does not sit in Vault because Vault stores source documents. It does not
sit on Home because Home starts and directs work. It does not sit in Firm
Intelligence because that area stores reusable firm judgment and outcomes.

Users can still start tabular work from anywhere:

- On Home, ask Cyrenza to review a deal or set of documents.
- In Vault, select files and choose `Analyze in deal`.
- In a Deal, open Deal Room directly.

Regardless of where it starts, a substantive Tabular Review persists in the
relevant Deal. Vault stores the source; the Deal owns the reviewed transaction
work.

If Vault files are not linked to a deal, Cyrenza asks the user to select an
existing deal or create a new one. Do not create a separate generic project or
matrix product.

## 7. The Tabular Experience

The product pattern is a **source-backed CRE Tabular Review**: one familiar grid
in which extracted, analysed, classified, manually entered, conditional, and
deterministically calculated values retain their professional state and source
evidence.

A Review chooses one row-subject model. Supported subjects are documents,
document groups, leases, tenants, units, financial lines, periods, lenders,
bids, draws, reports, and a deliberate custom subject. A document group is one
row supported by several documents—for example one base lease and all of its
amendments.

Columns are typed professional instructions or fields. They may extract,
analyse, classify, accept manual input, apply a condition, or perform a closed
deterministic CRE calculation. One Deal can therefore contain several Reviews;
it does not contain one enormous table for the entire transaction.

The shared table component must provide:

- Fast scrolling for large datasets
- Sticky headers and key columns
- Sort, filter, search, resize, and reorder
- Typed values such as currency, percentage, date, and status
- Inline correction
- Row and range selection
- Bulk actions
- AI-derived, human-reviewed, independently verified, locked, stale, and
  promoted state
- Exact cell-level evidence across one or more Deal documents
- Comments, flags, assignments, revisions, reruns, and export
- Ask Cyrenza about the current selection

The default table mode is exception-first. It prioritises material conflicts,
low-confidence extraction, missing evidence, unreviewed changes, and values
outside firm criteria. `Show all` reveals the full dataset. Users should not
review thousands of equally presented cells when only a small subset requires
judgment.

Selecting a sourced cell opens one evidence context with:

- The current value
- Source document and page
- Highlighted source text or table region
- Any conflicting source
- Review, correct, verify, lock, assign, comment, or flag actions when permitted

Do not build a complete Excel clone. Do not begin with macros, arbitrary
formatting, charts, or a generic schema builder. Build extraction, review,
evidence, correction, comparison, and approval well.

Native CRE schedules remain authoritative for Analysis. Flexible Review values
remain work product until an independently verified and locked cell is
explicitly promoted into a named authoritative Deal field. A rerun never
overwrites locked cells, and unpromoted values never silently change Brief or
Analysis. The complete implementation boundary is in
`docs/frontend/tabular_review_contract.md`.

## 8. Vault

Vault is a modern, minimal CRE evidence system. It is metadata-first, not
folder-first.

It provides:

- Upload
- Automatic CRE document classification
- Property and Deal linkage
- CRE metadata and effective dates
- Folders for imported data rooms and firm conventions
- Search
- Preview
- Versions
- Access controls
- Processing status
- Extraction and review status

The primary views are:

- By Deal
- By Property
- By document type
- Needs review
- Recently added
- Trash

Within a Deal, files are automatically grouped into offering/intake,
financials, leases, legal/title, physical/environmental, tax/insurance, and
underwriting/decision outputs. These groups are derived from metadata and do
not require users to maintain a prescribed folder tree.

The default list shows only file, CRE type, linked Deal/property, as-of date,
and status. Version, source party, effective period, access, and detailed
extraction metadata appear in one details panel when needed.

Vault does not become a data-analysis product.

Users may select files and ask Cyrenza a quick question. If the task creates
structured, durable work, Cyrenza moves it into a Deal.

The boundary is:

> Vault stores evidence. Deals turn evidence into structured work.

## 9. Firm Intelligence

Firm Intelligence is the firm's approved underwriting and decision memory.

It has one search-first surface and two user-facing collections:

1. **Precedents** — prior decisions, approved underwriting, comparable
   transactions, rationale, conditions, counterparties, and actual outcomes.
2. **Firm Playbook** — approved assumptions, criteria, thresholds, benchmarks,
   conventions, risk/mitigant patterns, and reviewer guidance.

The screen should contain:

- `What has the firm done before?` search
- a `Precedents | Firm Playbook` switcher
- a few CRE filters such as asset class, Deal type, geography, decision,
  effective date, price, cap rate, and DSCR
- a focused result list and evidence-backed detail view

When opened from a Deal, Firm Intelligence automatically uses Deal type, asset
class, geography, size, price, leverage, and risk profile to return a small
ranked set of relevant precedents. Do not show an undifferentiated knowledge
database.

Users can also ask Cyrenza questions over Firm Intelligence from Home, a Deal,
or the global assistant panel.

Do not present Firm Intelligence as another chatbot, file manager, or complex
knowledge graph.

## 10. Outputs and Evidence

The current artifact and citation rendering should be rebuilt visibly.

### Outputs

Outputs must look like professional CRE work products.

- PDF previews preserve pages and layout.
- DOCX previews preserve pagination, tables, headers, footers, and footnotes.
- XLSX previews preserve sheets, formatting, widths, and frozen panes.
- PPTX previews render actual slides.

The output viewer should use the full working canvas and provide only the
necessary controls: preview, version, review status, revise with Cyrenza, and
download.

### Evidence

Chat, Deal Room, Underwriting, Decision, Outputs, and Firm Intelligence use one
evidence interaction:

1. A quiet inline reference or source indicator.
2. Hover for a short preview.
3. Click to open the evidence panel.
4. Highlight the exact source passage or table region.

Raw provenance markers must never be visible. Avoid colorful citation-pill
clutter. Use color only for valid, conflicting, unsupported, or approved state.

## 11. What Happens to the Legacy Six

| Legacy area | CRE product treatment |
|---|---|
| Sessions | Becomes Home and Ask Cyrenza |
| History | Lives inside Home/Cyrenza, not primary navigation |
| Vault | Remains Vault |
| Workflows | Becomes invisible deal progress and actions |
| Firm Knowledge | Becomes Firm Intelligence |
| Artifacts | Becomes professional Outputs inside Deal Decision |

No work is lost merely because its old navigation item is removed. It is moved
to the professional CRE object where users expect to find it.

## 12. Technical Model

### Frontend routes

Keep routing small:

```text
/workspace
/workspace/deals
/workspace/deals/:dealId
/workspace/vault
/workspace/firm-intelligence
```

Deal views can be represented by a small query parameter or nested route:

```text
/workspace/deals/:dealId?view=brief
/workspace/deals/:dealId?view=deal-room
/workspace/deals/:dealId?view=underwriting
/workspace/deals/:dealId?view=decision
```

Do not create a route for each dataset, workflow step, or internal skill.

### Data flow

The core data flow is:

```text
Vault file
  -> linked to Deal
  -> normalized CRE dataset
  -> displayed in Deal Room
  -> reviewed/corrected by user
  -> reconciled and promoted into underwriting
  -> used in the decision package and Outputs
  -> final decision becomes Firm Intelligence
  -> actual outcome is compared with approved underwriting
```

### Shared table contract

The frontend should have one `ReviewTable` foundation. Each CRE dataset supplies:

- Column definitions
- Row data
- Typed cell metadata
- Review state
- Evidence references
- Allowed actions

Rent roll, lease, T-12, reconciliation, development budget, draw schedule,
underwriting, and comparable-deal views should adapt to this contract instead
of building unrelated table implementations.

### Cyrenza context contract

The same assistant component is mounted on Home and in the global panel. It
sends only the context needed for the current action:

```text
workspace_id
deal_id, when present
current_view
selected_file_ids
selected_dataset_id
selected_row_ids / cell range
firm_intelligence_reference_ids
```

The backend exposes one public Cyrenza/Concierge agent. Internal skills remain
invisible.

### Action behavior

Cyrenza responses can contain explicit application actions:

- Open deal
- Open file
- Open Deal Room or Underwriting view
- Create deal
- Link files to deal
- Propose table corrections
- Create underwriting scenario
- Generate or revise output

Material changes require confirmation or review. Conversation text alone must
not silently alter approved deal data.

## 13. Legacy Cleanup

Remove frontend code that does not support the four areas or required platform
infrastructure, including:

- AI Employee and specialist-agent selection
- Multi-industry presentation and onboarding
- Agent galleries, gradients, and personalities
- Daily briefs and watcher UI
- Generic project, teamspace, canvas, insights, and records remnants
- Hidden placeholders and unreachable workspace routes
- Generic workflow-builder presentation
- Removed backend API clients and types
- Old Vite scaffolding, stale mocks, and unused assets
- Admin controls for removed non-CRE backend features

Remove complete vertical slices: route, component, hook, store state, API client,
types, assets, tests, and copy.

Marketing, Learn, and administration are separate applications. Keep them only
where they have a current purpose, and remove the old multi-industry product
story from them.

## 14. Visual Rule

Modern means minimal, clear, fast, and professional. It does not mean decorative.

### Locked typography signature

`tracking-[-0.07em]` is a deliberate Cyrenza brand characteristic and must
remain. Do not remove it or describe it as a legacy defect. Build the hierarchy
through type size, weight, line-height, measure, contrast, alignment, and
spacing while preserving the Cyrenza tracking.

The tracking should become a named design token rather than being independently
repeated as an unexplained literal throughout components.

### Icon and symbol system

Do not treat a stock icon package as the Cyrenza icon system.

Cyrenza needs two controlled layers:

1. A bespoke Cyrenza symbol set for primary navigation, the assistant, and
   important CRE concepts such as deals, property, leases, rent roll,
   underwriting, diligence, outputs, and decisions.
2. One curated utility family for commodity actions such as search, close,
   download, upload, filter, sort, and more.

All symbols must share a defined grid, optical size, stroke/weight, corner
language, and alignment. Do not mix arbitrary icons from multiple libraries at
component level.

### Monochrome system

Black, white, and gray remain the Cyrenza palette. Monochrome does not mean
using the nearest gray or making every surface equally pale.

Define one semantic hierarchy for:

- Application frame
- Working canvas
- Raised surface
- Subtle surface
- Primary, secondary, and tertiary text
- Primary and secondary icons
- Subtle, standard, and strong borders
- Hover, selected, pressed, disabled, and focus states
- Primary and secondary actions

Pure black should be reserved for the highest emphasis. Pure white should be
reserved for the clearest working or document surface. Gray levels must create
structure without requiring extra borders and cards.

Status colors may communicate error, warning, success, conflict, and approval.
They are not part of the decorative brand palette.

Preserve:

- Neutral monochrome foundation
- Fine borders
- Compact controls
- Strong typography
- Calm whitespace
- Clear document and data focus

Use two densities:

- **Calm:** Home, conversations, reading, and output review
- **Dense:** Deals list, Deal Room tables, and underwriting grids

Avoid:

- Marketing copy inside the application
- Oversized headings
- Nested cards
- Decorative gradients
- Colorful agent identities
- Excessive badges
- Multiple open side panels
- Dashboard clutter

The frontend must have one source of truth for semantic colors. Competing token
definitions in global styles are not permitted.

Only one secondary panel should be open at a time: Cyrenza, evidence, document
preview, or row detail.

### Progressive disclosure rule

Each screen has three layers:

1. **Immediate** — the Deal position, material exception, or action required.
2. **Working** — the table, model, evidence, or decision package needed to act.
3. **Expert detail** — provenance, amendment chain, calculation bridge,
   history, permissions, and advanced metadata opened on demand.

Do not place all three layers on screen simultaneously. CRE depth is preserved
through drill-down, not through permanent visual density.

### Interaction economy

- Use one primary action per screen.
- Show no more than three recommended next actions on Deal Brief.
- Default to material exceptions instead of complete datasets.
- Open supporting evidence in place; do not make users navigate away.
- Preserve filters, selection, scroll position, and Deal context.
- Use direct verbs: `Review variance`, `Approve adjustment`, `Run downside`,
  `Prepare IC memo`, and `Record decision`.
- Avoid generic verbs such as `Create workflow`, `Run agent`, or `Process
  item`.

## 15. Build Order

1. Remove legacy workspace code and old API references.
2. Reduce the shell to Home, Deals, Vault, and Firm Intelligence.
3. Make Cyrenza the Home experience and global assistant.
4. Build upload/conversation-first Deal intake, Deals list, and the four-view
   Deal workspace.
5. Build one ReviewTable and evidence panel.
6. Connect rent roll, current-effective leases, T-12, reconciliation,
   diligence issues, and exception-first review in Deal Room.
7. Build Deal-specific deterministic Underwriting and the Decision view.
8. Rebuild professional Outputs and evidence rendering inside Decision.
9. Build metadata-first Vault views and the minimal Precedents/Firm Playbook
   experience.
10. Verify desktop, mobile, keyboard use, large datasets, and all states.

## 16. Final Test

The product is correct if a CRE professional can understand it immediately:

- Ask Cyrenza on Home.
- Open Deal Brief to understand the transaction.
- Use Deal Room to verify evidence and resolve material exceptions.
- Use Underwriting to test Deal economics.
- Use Decision to review, approve, and preserve judgment.
- Open Vault to find the source.
- Open Firm Intelligence to find approved precedent and the Firm Playbook.

Everything else is a capability inside those four areas, not another product.
