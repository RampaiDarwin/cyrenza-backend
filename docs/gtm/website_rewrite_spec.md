# cyrenza.com Rewrite Spec — CRE Refocus (2026-06-10)

> **For the frontend team.** Section-by-section change list against the live site
> (audited 2026-06-10). Strategy source: [`../CYRENZA_NORTH_STAR.md`](../CYRENZA_NORTH_STAR.md).
> **Why now:** the live site says "160 Knowledge Workers across 8 industries," which
> contradicts the CRE-only positioning in every credits/grant application and every
> design-partner email. Reviewers click the link. This gates the Anthropic Anthology
> application and Phase 3 outreach.
>
> **Phasing:** Phase A = copy-only swaps (hours, ship this week). Phase B = the cited-memo
> demo visual (after the Claude proof run lands — the screenshot IS the hero asset).

## The one-sentence identity everything must agree with

> **Cyrenza is the AI platform for commercial real estate — it turns a firm's deal
> documents into investment and credit memos a principal or lender can put their
> name on, every figure traced to its source.**

Do **not** name model vendors anywhere on the site (no "Claude/GPT/Gemini") — the moat
is the verification layer, not the model. (Vendor names belong in infra credit
applications only.)

---

## Section-by-section changes

### 1. HERO — REPLACE
- **Current headline:** "Your AI workforce is researching modeling reviewing…" (17-verb cycler)
- **Current subhead:** "160 dedicated Knowledge Workers across 8 industries…"
- **New headline (keep the existing verb-cycler component, swap the wordlist):**
  > "Your AI deal team is **underwriting · abstracting · modeling · reviewing · citing · drafting**"
  Static fallback: **"The AI platform for commercial real estate."**
- **New subhead:**
  > "Cyrenza turns deal documents — rent rolls, leases, operating statements — into
  > investment and credit memos your committee can sign: every figure traced to its
  > source, checked by adversarial review before it reaches you."
- **New primary CTA:** replace one "Talk to Sales" with **"Request a pilot memo"**
  (supporting line: *"Send us a rent roll. Get back a cited memo."*). Keep "Log in".

### 2. "Workers, not chatbots. Not copilots." — KEEP, light edit
The audit-trail framing is exactly right. Scope the examples to CRE (underwriting,
lease abstraction, memo drafting). Keep "complete reasoning trails suitable for audit."

### 3. "The production layer beneath professional work." — KEEP, scope to CRE
Swap generic professional-work examples for: rent-roll normalization, lease
abstraction, underwriting models, IC/credit memos.

### 4. "Eight industries. Specialised all the way down." — **REPLACE ENTIRELY**
- **New heading:** "The deal lifecycle. Specialised all the way down."
- **New content — the four stages (one card each):**
  1. **Abstract** — leases and rent rolls into structured, source-cited data.
  2. **Underwrite** — NOI, DSCR, debt yield, IRR — with every input traceable.
  3. **Memo** — the IC or credit memo, adversarially reviewed, ready to sign. *(hero card)*
  4. **Monitor** — covenants, expiries, and portfolio reporting from the same data.
- Remove all eight industry cards. No mention of other verticals.

### 5. "Your specialists never start cold." (Context Fabric) — KEEP, reframe
> "Cyrenza works from your firm's own corpus — prior deals, underwriting standards,
> house templates — so the tenth memo is sharper than the first."
(This is the firm-knowledge moat; keep the Context Fabric name if the team likes it.)

### 6. "Assign the work. Review the output." — KEEP, swap the example
Three steps stay; the example becomes: *upload the deal documents → assign
"underwrite + IC memo" → review the memo with every figure linked to its source page.*

### 7. "The output looks like yours." — KEEP and STRENGTHEN (this is the moat section)
Add the three concrete proof mechanics:
> "Every figure carries a citation to its source document and page. Conflicts between
> sources surface in a variance register — never silently resolved. An adversarial
> reviewer checks the memo before you see it, and anything unverified is flagged, not
> hidden."
**Phase B:** the section visual = a real screenshot of a cited memo with provenance
markers (asset produced by the Claude proof run).

### 8. "Inside the stack you already run." — TRIM (honesty fix)
Current page lists 13 tools incl. **Salesforce, Notion, Airtable, Dropbox — which do
not exist in the connector registry. Remove them.** Keep only what's real: Google
Workspace (Gmail/Drive), Microsoft 365 (Outlook/OneDrive/Teams), Slack — plus
"…and any MCP-compatible system" (the MCP bridge is real). Better framing for CRE:
"Bring deals from anywhere — email, drive, or your existing systems."

### 9. "Built for enterprise compliance." — REWRITE (two legal/honesty fixes)
- **CUT: "Your data is never used to train AI models."** As written this is FALSE
  while any free-tier model processes content. Replace with the safe, true version:
  > "Your documents stay in your tenant, isolated at the database layer. Cyrenza does
  > not train models on your data, and customer workloads run only on enterprise
  > model endpoints with no-training terms."
  **Frontend must not ship this sentence until backend confirms paid/enterprise
  endpoints are the only path for customer data (Bedrock flip — imminent).** Until
  then ship only the first clause ("Your documents stay in your tenant, isolated at
  the database layer.").
- **SOC 2 Type II / ISO 27001 "in progress" → "on our compliance roadmap"** unless an
  auditor is actually engaged. Keep (true): AES-256 at rest, TLS 1.3 in transit,
  per-tenant isolation (enforced row-level security).

### 10. Final section ("160 specialists…") — REPLACE
> **Heading:** "Built for the people who sign."
> **Body:** "Cyrenza is launching with commercial real estate investment teams,
> REITs, and property-finance lenders. We take a small number of design partners —
> your deals, your standards, a memo you can defend."
> **CTA:** "Request a pilot memo"

### NAV + FOOTER
- Nav: "Solutions" dropdown → three personas: **Investment teams · REITs & asset
  managers · Lenders**. "Knowledge Workers" → **"Deal Workflows"**. Keep Platform,
  Resources, Security, Pricing, Log in.
- Footer "Solutions" column: same three personas; **delete the 8-industry list.**
- Footer Platform column: keep (Sessions, Vault, Artifacts, Memory, Integrations…);
  rename "Knowledge Workers" → "Deal Workflows".
- Pricing page: out of scope here; if it shows per-vertical pricing, gate it behind
  "Pilot pricing on request" until validated with SA buyers.

### SEO / meta
- `<title>`: **Cyrenza — The AI platform for commercial real estate**
- Meta description: "Cyrenza turns deal documents into cited, signable investment and
  credit memos — every figure traced to its source. Built for CRE investment teams,
  REITs, and lenders."

## DO-NOT list (hard rules)
1. No customer logos, testimonials, or "trusted by" until real (there are none today).
2. No "SOC 2 attested/Type II" claims; roadmap language only.
3. No model-vendor names.
4. No revival of the 8-vertical / 160-agent copy anywhere (incl. og:tags, alt text,
   Solutions pages, blog boilerplate).
5. No "never trains on your data" absolute until the enterprise-endpoint condition
   is live and confirmed by backend.

---

## Addendum (2026-06-11) — claims that became TRUE since this spec was written

The spec predates the Phase-2 proofs. The following are now **evidence-backed** and should
strengthen the copy (each maps to a live test or a committed artifact in the backend repo):

1. **The hero claim is now literally demonstrable.** "Deal documents in → a committee-ready
   memo out, every figure footnoted to YOUR documents" — proven end-to-end (rent roll + T-12 +
   lease uploaded → 36 native Word footnotes referencing those exact files). The demo asset
   exists; a product screenshot/GIF of the footnote hover can be real, not mocked.
2. **Citation VERIFICATION is a separate, stronger claim than citation itself — use it.**
   Every vault citation is validated against the source store after synthesis; a citation
   that doesn't resolve is flagged on the document, not hidden. Honest line for the trust
   section: *"Our verification layer caught an AI model inventing a citation in our own live
   testing — and flagged it. That's the point."* (True: the `borrower-stated` catch.)
3. **Estimates are labelled.** Numbers the AI computed or assumed render as footnoted
   estimates/assumptions — visibly distinct from sourced figures, in every format (DOCX, PDF,
   XLSX, PPTX). "We mark what we couldn't source" is a differentiator no incumbent leads with.
4. **Approval-first workflow (plan mode) is real.** For formal deliverables the agent proposes
   its approach and STOPS for your approval before drafting. Trust-UX bullet: "It asks before
   it writes."
5. **Deliverables to name on the site (the wedge trio, all live):** IC/investment memo,
   lender-side credit memo, rent-roll normalization with a variance register ("we flag every
   place the roll disagrees with the leases behind it").
6. **New stats for the problem section (sourced):** Dealpath's survey of 100 institutional
   investors — 100% report fragmented data; 98% rank fixing it a top-24-month priority.
   Stanford HAI — corporate AI investment $582B in 2025, 2× YoY. Use the stats, REJECT the
   incumbent frame: our counter-position is **"No 24-month data project. Your documents, as
   they are, today."**
7. **Compliance roadmap line may add ISO 42001** (AI-governance) alongside SOC 2 — roadmap
   language only, same rule as §9. (Altus is certifying by end-2026; we should signal the
   same lane.)

Honesty rules from §9 are unchanged and still binding.

## Addendum 2 (2026-06-11) — the capabilities surface (founder asked: "no agents on the site?")

Deliberate ruling: **agents are not the merchandising unit — deliverables are.** The pre-pivot
site sold agent count; buyers buy outcomes ("a memo my committee accepts"), and only the wedge
trio is live-proven. But the spec as written killed the old agent claims without specifying a
replacement capabilities surface — that gap is real. Add ONE section:

**"What Cyrenza produces" — a deliverables grid, two rings:**

*Ring 1 — the wedge trio (hero treatment, proof-backed):*
- **Investment Committee memo** — footnoted to your deal documents
- **Credit memo (lender-side)** — sizing table, covenant package, stress matrix
- **Rent-roll normalization** — standardized schedule + variance register
  ("every place the roll disagrees with the leases behind it")

*Ring 2 — supporting deliverables (VERIFIED 2026-06-11: every item below is backed by a live
agent AND a synthesis template — 34/34 types check out; listed plainly, no proof framing).
Group under five headings:*

- **Underwriting & valuation:** underwriting memo · valuation report · ARGUS cash-flow
  summary · due-diligence summary
- **Leases & tenancy:** lease abstract / review · estoppel certificate review · CAM
  reconciliation · tenant credit review · net-lease memo
- **Debt & capital:** capital markets memo · debt placement package · private credit memo ·
  waterfall & promote analysis
- **Development & compliance:** development feasibility · condo conversion analysis · zoning
  & entitlements memo · entitlement risk memo · compliance memo · construction draw analysis ·
  tax abatement analysis
- **Asset & portfolio operations:** asset business plan · asset management report · property
  management report · acquisition pipeline summary · property tour memo · broker proposal ·
  workout / receivership memo · disposition memo

Each card may carry one quiet engine credit: "produced by a specialist agent trained on this
deliverable." That sentence is true for every item above (the agent exists and loads).

**Rules:** no agent COUNT anywhere; no per-agent pages yet; no "proven/tested" language on
Ring 2; the wedge trio may reference the footnote demo. An "Agents" nav item is OUT for this
phase — "Product" or "What it produces" is the surface. Revisit per-agent pages only when the
voice-polish pass closes and at least one design partner has used an agent beyond the trio.
