# Cyrenza CRE Frontend Product Directive

**Status:** Locked product direction
**Audience:** Product, design, frontend, and backend teams
**Scope:** Authenticated Cyrenza application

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

The platform can be technically sophisticated underneath. It must remain
simple to understand and use.

## 2. The Product Model

Each area has one job:

| Area | Job |
|---|---|
| Home | Ask Cyrenza and start or continue work |
| Deals | Hold active CRE work, structured analysis, and outputs |
| Vault | Hold source files and documents |
| Firm Intelligence | Hold reusable firm knowledge and precedents |

The boundaries are strict:

- Home is the command point.
- Deals are the workspaces.
- Vault is the source of truth.
- Firm Intelligence is institutional memory.
- Cyrenza connects all four.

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

- `Review the rent roll for Sandton Square.`
- `Find the latest valuation in Vault.`
- `How have we treated office vacancy above 20% before?`
- `Start a new deal from these documents.`

Home may show two compact lists below the composer:

- Continue working
- Needs your attention

Do not turn Home into a dashboard. No chart wall, KPI card grid, news feed,
daily brief, or separate workflow launcher.

Home initiates and navigates work. The durable work itself lives in Deals,
Vault, or Firm Intelligence.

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

### Deal workspace

A deal has four views:

1. **Overview**
2. **Documents**
3. **Analysis**
4. **Outputs**

#### Overview

Overview shows the current state of the deal:

- Key property and transaction facts
- Current stage
- Headline underwriting metrics
- Important risks or open items
- Next action
- Final decision when one exists

Keep this concise. It is a summary, not a second dashboard.

#### Documents

Documents is the deal-filtered view of Vault files.

It shows:

- Files linked to the deal
- Document type
- Current version
- Processing status
- Missing or conflicting information

The files remain in Vault. Deals do not create duplicate copies.

#### Analysis

Analysis is where the tabular product lives.

It includes the structured working views for the deal:

- Rent roll
- Lease abstracts
- Operating statements / T12
- Reconciliation and exceptions
- Underwriting scenarios
- Other deal-specific reviews

These are selected from one compact view switcher. They are not separate
top-level application pages.

#### Outputs

Outputs contains the professional work produced for the deal:

- Screening summary
- Underwriting workbook
- Reconciliation report
- Diligence report
- IC memo
- Credit memo
- Approval or decision package

Artifacts are called **Outputs** in the user interface. `Artifact` remains an
internal technical term only.

## 6. Where the Tabular Product Sits

The tabular product sits inside **Deals > Analysis**.

This is the final placement.

It does not sit in Vault because Vault stores source documents. It does not sit
on Home because Home starts and directs work. It does not sit in Firm
Intelligence because that area stores reusable precedents.

Users can still start tabular work from anywhere:

- On Home, ask Cyrenza to review a deal or set of documents.
- In Vault, select files and choose `Analyze in deal`.
- In a Deal, open Analysis directly.

Regardless of where it starts, a substantive review table opens and persists in
the relevant Deal under Analysis.

If Vault files are not linked to a deal, Cyrenza asks the user to select an
existing deal or create a new one. Do not create a separate generic project or
matrix product.

## 7. The Tabular Experience

The product pattern is a **document-backed review table**: a spreadsheet-like
working view in which extracted values remain connected to their sources.

It supports two simple row types:

- **Document rows:** one lease or report per row.
- **Entity rows:** one tenant, unit, lease, expense, comparable, or exception
  per row.

The shared table component must provide:

- Fast scrolling for large datasets
- Sticky headers and key columns
- Sort, filter, search, resize, and reorder
- Typed values such as currency, percentage, date, and status
- Inline correction
- Row and range selection
- Bulk actions
- AI-derived versus human-approved state
- Needs-review, reviewed, and approved state
- Exact source evidence for extracted values
- Ask Cyrenza about the current selection

Selecting a sourced cell opens one evidence panel with:

- The current value
- Source document and page
- Highlighted source text or table region
- Any conflicting source
- Accept, correct, or flag actions

Do not build a complete Excel clone. Do not begin with macros, arbitrary
formatting, charts, or a generic schema builder. Build extraction, review,
evidence, correction, comparison, and approval well.

Underwriting can use the same visual foundation but remains a purpose-built CRE
model rather than an unrestricted spreadsheet.

## 8. Vault

Vault is a modern, minimal file and document system.

It provides:

- Upload
- Folders
- Search
- Preview
- Versions
- Access controls
- Processing status
- Deal linkage

Vault does not become a data-analysis product.

Users may select files and ask Cyrenza a quick question. If the task creates
structured, durable work, Cyrenza moves it into a Deal.

The boundary is:

> Vault stores evidence. Deals turn evidence into structured work.

## 9. Firm Intelligence

Firm Intelligence is the firm's reusable CRE memory.

It provides one search and browse experience over:

- Prior deals
- Investment decisions
- Comparable transactions
- Accepted assumptions
- Return thresholds
- Approval conditions
- Rejection reasons
- Risks and mitigants
- Firm templates and preferred language

The screen should contain:

- Search
- A few useful filters
- A simple results list or table
- A focused detail view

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

Chat, Analysis, Outputs, and Firm Intelligence use one evidence interaction:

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
| Artifacts | Becomes Outputs inside Deals |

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
/workspace/deals/:dealId?view=overview
/workspace/deals/:dealId?view=documents
/workspace/deals/:dealId?view=analysis
/workspace/deals/:dealId?view=outputs
```

Do not create a route for each dataset, workflow step, or internal skill.

### Data flow

The core data flow is:

```text
Vault file
  -> linked to Deal
  -> normalized CRE dataset
  -> displayed in Deal Analysis
  -> reviewed/corrected by user
  -> used in underwriting and Outputs
  -> final decision becomes Firm Intelligence
```

### Shared table contract

The frontend should have one `ReviewTable` foundation. Each CRE dataset supplies:

- Column definitions
- Row data
- Typed cell metadata
- Review state
- Evidence references
- Allowed actions

Rent roll, lease, T12, reconciliation, and comparable-deal views should adapt
to this contract instead of building unrelated table implementations.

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
- Open Analysis view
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
- **Dense:** Deals list and Analysis tables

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

## 15. Build Order

1. Remove legacy workspace code and old API references.
2. Reduce the shell to Home, Deals, Vault, and Firm Intelligence.
3. Make Cyrenza the Home experience and global assistant.
4. Build Deals list and the four-view Deal workspace.
5. Build one ReviewTable and evidence panel.
6. Connect rent roll, leases, T12, reconciliation, and underwriting.
7. Rebuild Outputs and evidence rendering.
8. Build the minimal Firm Intelligence browse/search experience.
9. Verify desktop, mobile, keyboard use, large datasets, and all states.

## 16. Final Test

The product is correct if a CRE professional can understand it immediately:

- Ask Cyrenza on Home.
- Open a Deal to do the work.
- Open Vault to find the source.
- Open Firm Intelligence to find what the firm already knows.

Everything else is a capability inside those four areas, not another product.
