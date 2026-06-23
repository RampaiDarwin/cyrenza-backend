# Tier 1 — Quick Wins (must ship before Phase 12 anchor pitches)

5 items, total ~5 days. No copywriting required — all source content is in this folder. Effort estimates assume one frontend engineer with content support.

---

## T1.1 — Replace "80" with "160" everywhere; per-vertical counts replace "10 per vertical"

**Effort:** 0.5 days
**Owner:** Frontend
**Depends on:** nothing

### What changes

Every public mention of "80 AI Knowledge Workers" or "10 dedicated Knowledge Workers per industry" must update to **160** and the per-vertical counts below.

### Per-vertical counts (verified against backend registry)

| Vertical | Current site claim | Correct count |
|---|---:|---:|
| Legal | 10 | **28** |
| Finance | 10 | **30** |
| Insurance | 10 | **26** |
| Commercial Real Estate | 10 | **17** |
| Residential Real Estate | 10 | **14** |
| Consulting | 10 | **17** |
| Marketing | 10 | **14** |
| Business (Operations) | 10 | **14** |
| **TOTAL** | **80** | **160** |

### Specific page edits

| Page | Find | Replace with |
|---|---|---|
| Homepage hero subhead | "10 dedicated Knowledge Workers per industry — each engineered…" | "Up to 28 dedicated Knowledge Workers per industry — each engineered…" *(or equivalent that doesn't pin to "10")* |
| Homepage "8 Verticals. 80 Specialists." headline | "8 Verticals. 80 Specialists." | "**8 Verticals. 160 Specialists.**" |
| Homepage "8 industries, each staffed with 10 Knowledge Workers" | as quoted | "8 industries, **each staffed with 14 to 30 specialists** built from the ground up for that sector." |
| Homepage final CTA | "Every vertical gets its own workforce — 10 Knowledge Workers engineered…" | "Every vertical gets its own workforce — **14 to 30 specialists** engineered…" |
| Homepage footer | "80 AI Knowledge Workers purpose-built for 8 industry verticals" | "**160 AI Knowledge Workers** purpose-built for 8 industry verticals" |
| All 7 platform pages footer | "80 AI Knowledge Workers..." | "**160 AI Knowledge Workers**..." |
| All 8 solution pages headline | "10 Knowledge Workers engineered for [vertical]" | "**[count] Knowledge Workers** engineered for [vertical]" — using the table above |
| `/knowledge-workers` page | "80 specialized agents across 8 verticals" | "**160 specialised agents** across 8 verticals" |

### Definition of done

- Every page that mentions agent counts shows the correct numbers (per the table)
- The numbers add up: 28 + 30 + 26 + 17 + 14 + 17 + 14 + 14 = 160
- Footer is updated everywhere (it appears on every page)
- No leftover "80" or "10 per industry" anywhere in the codebase

---

## T1.2 — Add the 80 missing specialist agents to `/knowledge-workers` + each `/solutions/<vertical>` page

**Effort:** 2-3 days
**Owner:** Frontend + content
**Depends on:** T1.1 (count update lands first)

### What changes

The `/knowledge-workers` page currently lists exactly the 80 "original" agents (10 per vertical). The 80 specialist agents added in Phase 3 + Phase 8 are not on the public site.

This deliverable adds them. The full agent dataset is in `data/agents_full_inventory.json` — render it.

### Source data structure

Each agent entry in `agents_full_inventory.json`:

```json
{
  "agent_id": "legal-ma-due-diligence",
  "vertical": "legal",
  "vertical_label": "Legal",
  "display_name": "Cyrenza M&A Due Diligence Agent",
  "short_description": "Buy-side and sell-side M&A diligence — fundamental + business reps...",
  "long_description": "<full description>",
  "primary_artifact_type": "due_diligence",
  "primary_artifact_label": "Due diligence memo",
  "key_frameworks": ["DGCL § 251", "HSR Act", "R&W insurance", "..."],
  "tool_count": 11,
  "in_original_80": false,
  "added_in_phase": "phase_3_or_8_specialist"
}
```

### Recommended rendering

**On `/knowledge-workers`:**

- 8 vertical sections, one per vertical
- Within each vertical, list every agent (`in_original_80: true` first, then specialist additions)
- Per-agent card: display name + short description + primary artifact label + 2-3 key frameworks
- Optional UI affordance: a "Specialist" badge on cards where `in_original_80 == false`, so prospects can see which are post-Phase-8 additions

**On each `/solutions/<vertical>` page:**

- Replace the current "10 Knowledge Workers" list with the full per-vertical roster
- Use the "in_original_80" flag if you want to render specialists with a visual treatment (e.g. "Specialist additions" subsection)
- Don't lose the existing agent descriptions for the original 80 — those are good copy; merge with the inventory data

### Display name conventions

Some agents in the inventory have `display_name` that starts with "Cyrenza" (e.g. "Cyrenza Bankruptcy Counsel Agent"); others start with "Cy" (e.g. "Cy Brand Strategy & Research Agent"). The current `/knowledge-workers` site uses "Cy" everywhere. Recommend the FE team normalises to **"Cy [Agent Name] Agent"** at render time — the underlying data preserves the canonical name from the YAML, and the renderer applies the public-facing convention.

A simple normaliser:

```typescript
function publicDisplayName(yamlName: string): string {
  // YAML may use 'Cyrenza X Agent' or 'Cy X Agent'. Normalise to 'Cy X Agent'.
  return yamlName
    .replace(/^Cyrenza\s+/i, 'Cy ')
    .replace(/^(?!Cy\s)/i, 'Cy '); // ensure prefix when missing
}
```

### Why this matters

These 80 specialists are the platform's depth play. They include the highest-leverage agents in the entire portfolio — `finance-pitchbook-production` (full IB pitchbook generation), `legal-ma-due-diligence` (M&A diligence memos), `insurance-reinsurance-treaty-review` (reinsurance treaty analysis), `legal-securities-counsel` (10-K/Q drafting), `consulting-mbb-slide-builder` (pyramid-principle decks). Hiding them from the public site is the single biggest credibility loss in current Cyrenza marketing.

### Definition of done

- 160 agent entries on `/knowledge-workers` (verify count by inspecting rendered DOM)
- Each `/solutions/<vertical>` page shows that vertical's full roster (28/30/26/17/14/17/14/14)
- Each agent card has at minimum: display name, short description (≤220 chars), primary artifact label, ≤3 frameworks
- Mobile responsive — agent grids should stack cleanly on small screens
- SEO: each agent's display name should appear in an `<h3>` or similar so search engines index them

---

## T1.3 — Replace `/platform/integrations` partner list

**Effort:** 0.5 days
**Owner:** Frontend + content

### What changes

The current page lists "Slack, Microsoft 365, Google Workspace, Salesforce, and hundreds more." None of these are actual built integrations.

Replace with the 6 real connectors. Source: `data/connectors_inventory.md`.

### Real connectors (per backend repo: `cyrenza/connectors/`)

1. **QuickBooks Online** (Finance vertical) — trial balance, P&L, balance sheet pull
2. **Clio** (Legal vertical) — matter documents
3. **Google Analytics 4** (Marketing vertical) — traffic, conversions, top pages
4. **HubSpot** (Marketing vertical) — contacts, deals, companies
5. **BambooHR** (Business Operations vertical) — employee directory, time-off
6. **MCP Bridge (Custom)** — connect any MCP-compatible system; the enterprise extensibility story

### Why this matters

A prospect who reads the current page and asks "do you connect to Salesforce?" gets a "no" that contradicts the marketing. That's a sales-cycle credibility risk.

The MCP Bridge is also a meaningful enterprise extensibility story — the page currently doesn't mention it, but it's the one connector type that lets enterprise customers connect any internal system without waiting for Cyrenza to build a native integration.

### Definition of done

- `/platform/integrations` shows exactly the 6 real connectors with logos + 1-line description each
- "Slack / Microsoft 365 / Google Workspace / Salesforce / hundreds more" copy removed
- "+ MCP Bridge for any compatible system" tagline appears prominently
- (Optional but recommended) "Coming soon" subsection if you want to signal the roadmap (per the 7-at-10x plan, iManage / NetDocuments / Datasite / Argus / Guidewire / MLS RESO are in flight) — but only list ones actually in active build, not aspirational mentions

---

## T1.4 — Name the actual models on `/platform/models`

**Effort:** 0.5 days
**Owner:** Frontend + content

### What changes

The current page says "Cyrenza operates across multiple leading AI models" without naming any of them. Replace with the named tier registry. Source: `data/models_tier_table.md`.

### Named tier strategy (per `cyrenza/llm/registry.py`)

| Tier | Model | Use case |
|---|---|---|
| **basic** | GPT-5.4 Nano | Classification, routing, cheap operations |
| **standard** | Claude Haiku 4.5 | Batch insight synthesis, background tasks |
| **advanced** | Claude Sonnet 4.6 | Primary agent model, extraction, analysis |
| **expert** | Claude Opus 4.6 | Complex reasoning, high-stakes analysis |
| **frontier** | Claude Opus 4.6 | Highest capability tasks |
| **routing** | Gemini 2.5 Flash | Fast agent classification |
| **long context (>100K tokens)** | Gemini 2.5 Pro (1M context) | Documents larger than standard context |
| **embeddings** | OpenAI text-embedding-3-small | Vector search across vault corpora |

### Fallback chain story

Cyrenza's model dispatcher uses a **provider fallback chain**: Anthropic → OpenAI → Google. If the primary provider is unavailable, the tier falls through to the next provider's equivalent-tier model. This is enterprise-resilient by design — no single provider outage takes the platform down.

### Why this matters

Naming Claude Opus / Sonnet / Haiku and GPT-5.4 / Gemini 2.5 is **table stakes** for enterprise AI buyers. They evaluate platforms on model strategy. "We use leading models" is read as evasion. The actual story (tiered routing + provider fallback) is also defensibly differentiated — tell it.

### Definition of done

- `/platform/models` shows the named tier table
- Fallback chain (Anthropic → OpenAI → Google) is described
- Embeddings provider (OpenAI text-embedding-3-small) is listed
- "Multi-model, by design" hero copy can stay; the body needs the substantive update

---

## T1.5 — Add SOC 2 + ISO 27001 timeline to `/security`

**Effort:** 0.5 days
**Owner:** Frontend + content (sign-off from Darwin on dates)

### What changes

The homepage says "SOC 2 Type II certification in progress. ISO 27001 planned." The Security page is silent on certifications. Inconsistency. Source: `data/certifications_timeline.md`.

### Recommended copy (place under "Compliance Certifications" or similar heading)

> **SOC 2 Type II — in progress.** Audit fieldwork underway with target attestation by [Q4 2026]. Type I report available upon NDA-protected request.
>
> **ISO 27001 — planned.** Gap assessment scheduled for Q1 2027; certification target Q3 2027.
>
> **HIPAA Business Associate Agreement** — available for healthcare and L&H insurance customers under the Data Processing Addendum.
>
> **GDPR / CCPA / CPRA / VCDPA / CPA / CTDPA / UCPA / TDPSA / LGPD / PIPEDA** — all addressed in the Privacy Policy + Data Processing Addendum.
>
> **Annual penetration testing** by an independent third-party firm; reports available to Enterprise customers under NDA.

### Open question for Darwin

The dates above are placeholders. Before this lands, confirm:
- Actual SOC 2 Type II target attestation month
- ISO 27001 timeline
- Whether to publicly commit to specific dates (recommended) or use "in progress" language

### Definition of done

- `/security` page has a Compliance Certifications section
- Homepage "SOC 2 Type II in progress" claim is consistent with the Security page
- HIPAA BAA mention exists somewhere visible (insurance prospects look for this)
- Dates are real, not aspirational
