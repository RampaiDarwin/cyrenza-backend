# cyrenza.com Site-Copy Audit

**Date:** 2026-05-06
**Scope:** 30 pages — homepage + 7 platform + 8 solutions + 1 knowledge-workers + 1 security + 12 legal
**Objective:** Cross-reference every public claim against the platform's actual state (post Wave 1-4: 160 agents, 295 artifact_types, 4-marker provenance, RLS on 57 tables) and against Phase 12 anchor-customer positioning.

---

## TL;DR

**The site is materially understating the platform.** The biggest claim — "80 AI Knowledge Workers across 8 verticals" — is half the actual count. Reality is **160 customer-facing agents** (Legal 28 + Finance 30 + Insurance 26 + CRE 17 + Residential 14 + Consulting 17 + Marketing 14 + Business 14). Phase 8 added the second 80 agents in Q4 2025; the public site has not caught up. This is the single highest-impact fix before Phase 12 anchor pitches.

**Six other strategic gaps:**
1. The Models page names zero specific models — should name Claude Opus 4.6 / Sonnet 4.6 / Haiku 4.5, GPT-5.4, Gemini 2.5 Pro
2. The Integrations page lists Slack/M365/Google Workspace/Salesforce as integration partners — none of these are actual built connectors. The actual connectors (QuickBooks, Clio, GA4, HubSpot, BambooHR, MCP Bridge) aren't named
3. The Sources page is generic copy — should be the showcase for the four-marker provenance system (PROV/WEB/FACT/CONSULT) which is a genuine moat
4. The Artifacts page is generic — should showcase 295 template_specs, 9 renderers, 4 named appendix sections, reviewer pass + quality gate
5. The Vault page is generic — should mention RAG, vector store, RLS, byte budgets, encryption envelope architecture
6. The Security page makes no SOC 2 claim while the homepage says "SOC 2 Type II in progress" — inconsistency

**Legal pages: solid foundation, two material concerns:**
- $250K liability cap is low for enterprise customers; $500K data-breach cap is also low
- AI Policy doesn't cite the EU AI Act (Article 50 transparency obligations) — should add for European deals

**Naming inconsistency:** "Real Estate" in nav refers to residential; URL is `/solutions/real-estate`. Should be `/solutions/residential-real-estate` for clarity. The homepage footer lists both "Real Estate" and "Commercial Real Estate" — confusing.

---

## 1. The headline gap — agent count

### What the site says (every page)

> "80 AI Knowledge Workers purpose-built for 8 industry verticals — not adapted, engineered."
>
> "10 dedicated Knowledge Workers per industry — each engineered with the reasoning, terminology, and workflows native to their sector."

### What the platform actually has (post-Phase 8)

| Vertical | Site claims | Actual platform | Gap |
|---|---:|---:|---|
| Legal | 10 | **28** | 18 agents missing from public surface |
| Finance | 10 | **30** | 20 agents missing |
| Insurance | 10 | **26** | 16 agents missing |
| Commercial RE | 10 | **17** | 7 agents missing |
| Residential RE | 10 | **14** | 4 agents missing |
| Consulting | 10 | **17** | 7 agents missing |
| Marketing | 10 | **14** | 4 agents missing |
| Business | 10 | **14** | 4 agents missing |
| **TOTAL** | **80** | **160** | **80 agents missing — half the platform** |

### Specific agents missing from public solution pages

**Legal (18 missing):** legal-bankruptcy-counsel, legal-board-pack, legal-cap-table-maintenance, legal-class-action, legal-employment-law, legal-energy-environmental, legal-government-contracts, legal-hsr-filing, legal-international-counsel, legal-investigation-timeline, legal-ma-due-diligence, legal-patent-prosecution-support, legal-privacy-counsel, legal-real-estate-counsel, legal-securities-counsel, legal-tax-counsel, legal-trial-prep, legal-white-collar.

These 18 include the *highest-leverage* legal specialists for AmLaw 100 anchor demos: M&A due diligence, securities counsel (Reg M-A, 10-K/Q drafting), tax counsel (338(h)(10) + Section 1031), trial prep (voir dire + jury selection), white collar (DOJ + FCPA + DPA). Hiding them from the public site is a strategic positioning loss.

**Finance (20 missing):** finance-pitchbook-production (the highest-leverage finance agent — IB pitchbooks), finance-lbo-model-narrative, finance-fairness-opinion, finance-pe-deal-execution, finance-sell-side-advisory, finance-fund-formation, finance-credit-memo, finance-equity-research, finance-fixed-income-research, finance-impairment-testing, finance-restructuring, finance-s1-section-drafting, finance-spac-advisory, plus 7 others.

These map directly to the highest-TAM workflows for boutique IB / mid-market PE anchor demos.

**Insurance (16 missing):** insurance-reinsurance-treaty-review, insurance-claims-reserve-analysis, insurance-cat-model-commentary, insurance-cyber, insurance-directors-officers, insurance-environmental, insurance-marine, insurance-life-settlement, insurance-ils-cat-bond, insurance-workers-comp, plus 6 others.

The reinsurance + cat-bond + ILS specialists are exactly what reinsurance brokers + carriers want to see in a demo.

### Why this matters

Phase 8 was the depth-build phase. Phase 8 + Phase 8 Extension Waves shipped the 80 net-new specialists that sit *underneath* the original 80 generalists. The site is currently advertising the platform's pre-Phase-8 state. Anchor customers comparing Cyrenza to Harvey (which brags about 60+ legal-specific agents) will conclude Cyrenza has 10 legal agents — and they'd be wrong by 18.

### Fix

Update every "80" → "160", every "10 per vertical" → vertical-specific count (28 / 30 / 26 / 17 / 14 / 17 / 14 / 14). Update each solutions page to list all of that vertical's agents (not the first 10). Update the `/knowledge-workers` page to enumerate all 160.

Estimated effort: 2-3 days of copy work + frontend update. Single highest-ROI item in this audit.

---

## 2. Per-page audit — Platform

### 2.1 `/platform/sessions`

**Current state:** title + 1-sentence description ("Start focused work sessions with AI Knowledge Workers") + same generic CTA + same "80 agents" footer. **Effectively a placeholder.**

**What it should say:** Sessions are the Cyrenza chat surface. Specifics worth advertising:
- SSE streaming with the Anthropic content-block model (9 event types)
- Multi-round agentic loop with tool dispatch (MAX_TOOL_ROUNDS guardrail)
- Auto-routing to the right specialist agent via embedding + cosine similarity
- Real-time transparency: every tool call surfaces in a "tool_executing" event before it runs
- Per-conversation context window with vault file attachment + folder fan-out
- Inline citations rendered as `[1]` / `[W1]` / `[F1]` / `[C1]` during streaming, not after

**Fix priority:** medium. Anchor-customer demos happen in Sessions, so the page should sell the streaming + transparency story.

### 2.2 `/platform/records/vault`

**Current state:** "Vault Secure Document Storage. Securely store and organize all your documents with AI-powered search." Generic.

**What it should say:**
- Vault = tenant-scoped document store with per-tenant encryption (Fernet envelope architecture, AES-256 at rest, per-tenant keys)
- RAG ingestion via Weaviate (vector store) + OpenAI text-embedding-3-small
- Per-tenant byte budget enforcement (`vault/byte_budget.py`) — hard caps prevent runaway embed spend
- RLS on `vault_files` + `vault_folders` (Postgres row-level security; refuses boot if any policy missing)
- Soft-delete with 30-day retention
- Folder fan-out resolution (`vault_fetch_folder`) for batch workflows
- Signed URLs with short TTL + replay-window protection
- 56-table RLS audit at every boot (now 57 tables post-Wave-4)

**Fix priority:** high. Vault is one of the top three product surfaces customers evaluate.

### 2.3 `/platform/records/artifacts`

**Current state:** "Access AI-generated reports, analyses, and deliverables. Every artifact is versioned, searchable, ready for review or export." Generic, no detail.

**What it should say:**
- 295 artifact templates across 8 verticals — every template has structured sections + per-section minimum word counts + per-vertical guidance
- 9 output formats: DOCX, PDF, PPTX, XLSX, CSV, JSON, Markdown, HTML, TXT
- Every artifact runs through an 8-stage synthesis pass: spec → format-advisor → template resolution + optional-section picker → synthesize → quality gate → reviewer agent → render → integrity gate → persist → firm-knowledge auto-ingest
- Specialist reviewer agents per vertical (system-reviewer-legal-transactional, system-reviewer-finance-research, etc.) — fail-open if reviewer outage
- Quality gate enforces: required-section coverage (Jaccard ≥ 0.8 OR Levenshtein ≥ 0.85), audience word floor, narrative ratio ≥ 3x, provenance coverage ≥ 80% on numeric claims, hedge density ≤ 30%
- Four named appendix sections per artifact: Sources / Web Sources / Key Facts / Consulted Specialists — every claim citable
- Versioning with parent_artifact_id + is_latest flag
- 30-day soft-delete + signed download URLs

**Fix priority:** highest after the 80→160 fix. Artifacts is the deliverable surface — anchor customers grade you on artifact quality. Currently the page tells them nothing.

### 2.4 `/platform/records/encyclopedia`

**Current state:** "Build a living knowledge base that grows with your organization." Generic.

**What it should say:**
- Tenant-scoped firm-knowledge moat — every artifact your team produces auto-indexes into the firm's RAG corpus (T8 Loop A)
- `firm_knowledge_check` agent tool — every customer-facing agent (160/160) consults firm history before any categorical claim
- Verification-Before-Denial guardrail: model literally cannot say "the firm has not previously addressed X" without first running the check
- Auto-indexed artifacts get a `[FIRM:artifact_id:matter_or_topic]` citation marker so cross-deal references are traceable
- Per-tenant prompt overrides (T8 Loop B) — firm-specific style + house rules learned from edit-clustering on workflow outputs
- Encyclopedia is the institutional-memory layer that makes Cyrenza compounding-value vs. Harvey/Hebbia (which ship per-matter without firm-knowledge crossover)

**Fix priority:** high. The firm-knowledge moat is one of Cyrenza's top three differentiators and the page currently sells it as a generic wiki.

### 2.5 `/platform/records/sources`

**Current state:** "Connect and manage data sources for AI Workers to reference. Bring in data from databases, APIs, file systems, and third-party services." Generic.

**What it should say:**
- The four-marker provenance system: `[PROV:chunk_id:source_file_id:page]` for vault, `[WEB:url_hash:domain:date]` for web, `[FACT:fact_id:source_id:kind]` for structured facts (knowledge graph / answer box / aggregate), `[CONSULT:consultation_id:from_agent:to_agent]` for cross-specialist consultations
- Every numeric claim in every artifact carries one of these markers — quality gate enforces ≥80% coverage at ≥2 numeric claims
- CONSULT marker is **transitive** — when agent A consults agent B, B's underlying PROV/WEB/FACT markers surface in A's appendix. Agent attribution doesn't hide the evidence chain.
- Trust-tier badging on web sources: primary / secondary / untrusted (with `[?]` orphan sentinel for unresolvable markers — visible, never silent)
- Anthropic-style citation streaming during the artifact synthesis call, not retrofitted after
- Per-tenant trust overrides (`tenant_trust_overrides` table) — let firms downgrade or upgrade specific domains for their own work

**Fix priority:** highest. Provenance is *the* moat. The current page is a 1-paragraph placeholder where it should be a 800-word product story.

### 2.6 `/platform/integrations`

**Current state:** "Connect with Slack, Microsoft 365, Google Workspace, Salesforce, and hundreds more." None of these are actual connectors.

**Real platform connectors (built today):**
- `cyrenza/connectors/finance/quickbooks.py` — QBO trial balance, P&L, balance sheet
- `cyrenza/connectors/legal/clio.py` — Clio matter documents
- `cyrenza/connectors/marketing/google_analytics.py` — GA4 traffic, conversions, top pages
- `cyrenza/connectors/marketing/hubspot.py` — HubSpot contacts, deals, companies
- `cyrenza/connectors/business/bamboohr.py` — BambooHR employee directory, time-off
- `cyrenza/connectors/mcp_bridge.py` — MCP Server (Custom) — any MCP-compatible system

**Fix priority:** high. The page is currently both **overpromising** (claiming integrations that don't exist) and **underclaiming** (not naming the ones that do, including the MCP Bridge which is a meaningful enterprise extensibility story). This is a sales-cycle credibility risk — a prospect who asks "do you connect to Salesforce?" will get a "no" that contradicts the marketing page.

Recommend: list the 6 actual connectors with logos + a "+ MCP Bridge for any compatible system" tagline. Drop "Slack / M365 / GWorkspace / Salesforce" until they exist.

### 2.7 `/platform/models`

**Current state:** "Cyrenza operates across multiple leading AI models. The platform handles model selection automatically." Names zero models.

**Real platform model registry (`cyrenza/llm/registry.py`):**
- **Tier basic:** GPT-5.4-nano (classification, routing, cheap operations)
- **Tier standard:** Claude Haiku 4.5 (batch insight synthesis, background tasks)
- **Tier advanced:** Claude Sonnet 4.6 (primary agent model, extraction, analysis)
- **Tier expert:** Claude Opus 4.6 (complex reasoning, high-stakes analysis)
- **Tier frontier:** Claude Opus 4.6 (highest capability tasks)
- **Routing:** Gemini 2.5 Flash (fast agent classification)
- **Long context (>100K tokens):** Gemini 2.5 Pro (1M context window)
- **Background tasks:** Claude Haiku 4.5 (correction detector, deadline extractor, summary digests)
- **Embeddings:** OpenAI text-embedding-3-small
- **Fallback chains:** Anthropic → OpenAI → Google (automatic on provider failure)

**Fix priority:** high. Naming Claude Opus, Sonnet, Haiku, GPT-5.4, Gemini 2.5 is **table stakes** for enterprise AI buyers — they evaluate platforms on model strategy. Saying "we use leading models" is treated as evasion.

The model strategy is also defensibly differentiated: tiered model selection per task + provider fallback chain + tier-specific model picking. That's a real engineering story; tell it.

---

## 3. Per-page audit — Solutions (the 8 verticals)

### Cross-cutting issues (apply to all 8 solution pages)

**A. "10 Knowledge Workers" claim — wrong everywhere.** Already covered in §1.

**B. Agent name format inconsistency.** All 80 agents named on the public site have the format "Cy [Domain] & [Function] Agent" (e.g. "Cy Contract Review & Drafting Agent"). The actual platform uses `agent_id` strings like `contract-review`, `legal-ma-due-diligence`. The mapping is fine, but the public-name conventions should be applied consistently to the missing 80 agents too — currently the 80 specialist Phase 8 agents have no public-facing display names at all.

**C. Numeric claims need ground-truthing.** Several solutions pages cite specific accuracy thresholds and similarity scores:
- Legal: "0.9 faithfulness threshold" — need to verify in `cyrenza/tools/artifact_synthesis/quality_gate.py`. Per-industry thresholds exist; legal-specific 0.9 should be auditable.
- Insurance: "99.9% premium calculation precision" — what test or eval shows this? Is there a public benchmark?
- CRE: "99%+ lease abstraction accuracy" — same question
- Consulting: "±15% TAM/SAM/SOM validation" — is this measured?

If these claims aren't backed by published evals, they're marketing puffery that an enterprise buyer will challenge. Either (a) ship a public eval scoreboard backing each claim, or (b) soften to qualitative ("tight tolerance" not "99.9%").

**D. Frameworks named on solution pages are all real.** Spot-checked Legal (Shepardize, Bluebook, BSA/AML, GDPR, COSO), Finance (DCF, CAPM, WACC, GAAP, ASC 805, SOX), Insurance (NAIC, ASOP, NCCI, ACORD), CRE (USPAP, NCREIF, BOMA, CERCLA, FIRREA), Consulting (MECE, BCG matrix, Porter, NAICS-5416). All these match what the agents' system prompts actually invoke. **This is the strongest part of the site.**

### 3.1 `/solutions/legal`

**Strengths:** lists the 10 original agents accurately; framework callouts (Shepardize, Bluebook, BSA/AML, GDPR, COSO, FCPA) are accurate; "0.9 faithfulness threshold" claim is auditable.

**Gaps:**
- **18 specialist agents missing** (see §1)
- "10 Knowledge Workers engineered for precision legal analysis" — should be 28
- "100% privilege capture" claim is extraordinary; needs eval backing
- No mention of: ABA Model Rule 1.6 (confidentiality), ABA 5.3 (non-lawyer assistance — relevant for AI), ethical-wall enforcement (the platform has `WallRow` migration 067 + Phase 1 design for it)

**Fix priority:** highest. Legal is one of the two anchor verticals.

### 3.2 `/solutions/finance`

**Strengths:** strong workflow language (DCF, LBO, SOTP, NAV, Brinson, VaR); accurate framework citations.

**Gaps:**
- **20 specialist agents missing** — including the single-highest-leverage agent across the entire platform: `finance-pitchbook-production` (full IB pitchbook generation)
- "$50,000 human review threshold" — confirm this is actually wired into the artifact pipeline
- "0.95 confidence floor for SEC filings" — needs eval backing
- No mention of MNPI (material non-public information) handling — critical for IB anchor pitches; the platform has Chinese-wall design (`WallRow`) that could be advertised here
- No mention of ASC 606 (revenue recognition) or ASC 842 (leases) — high-frequency engagements

**Fix priority:** highest. Finance is the second anchor vertical.

### 3.3 `/solutions/insurance`

**Strengths:** specialised insurance frameworks named correctly (NAIC, ISO, NCCI, ASOP, ACORD); "7-step coverage analysis" + "5-component risk analysis" are auditable.

**Gaps:**
- **16 specialist agents missing** — including reinsurance-treaty-review, claims-reserve-analysis, cat-model-commentary, ILS-cat-bond, life-settlement, cyber, directors-officers, marine, environmental, workers-comp
- "99.9% premium calculation precision" needs eval backing
- ">95% first-submission approval target" — same
- No mention of HIPAA Business Associate Agreement (HIPAA BAA available is mentioned in privacy policy but not on the insurance solution page — should cross-link)
- No mention of state-by-state regulator coverage (NY DFS, CDI, etc.)

### 3.4 `/solutions/commercial-real-estate`

**Strengths:** USPAP + NCREIF + BOMA + CERCLA references are real and specialist; lease-abstraction language matches actual capability.

**Gaps:**
- 7 specialist agents missing
- No mention of CBRE / JLL / Cushman & Wakefield report formats (industry-standard deliverables)
- No mention of Argus integration (the dominant CRE underwriting tool — would be a major credibility signal even if just a Roadmap mention)
- "$100 pro forma tolerance" — needs eval backing

### 3.5 `/solutions/real-estate` (residential — but URL says generic "real-estate")

**Strengths:** RESPA / TILA / Fair Housing Act references are correct; CMA + GRM + DTI mentions are appropriate.

**Gaps:**
- URL is `/solutions/real-estate` but content is residential-specific. Should be `/solutions/residential-real-estate` for clarity (and to mirror the existing `/solutions/commercial-real-estate` pattern)
- 4 specialist agents missing
- No mention of MLS-RESO Web API integration
- No mention of NAR Code of Ethics

### 3.6 `/solutions/consulting`

**Strengths:** MECE + McKinsey 7-S + BCG matrix + Porter + Ansoff references are accurate; NAICS-5416 is the right SIC code.

**Gaps:**
- 7 specialist agents missing
- No mention of pyramid principle or SCQA storytelling (industry-standard deliverable shapes)
- No mention of expert network integrations (GLG / AlphaSights / Third Bridge — all roadmapped per the 7-at-10x plan, but consulting customers would notice the gap)
- "+5–10% improvement in win rates" claim needs context — proposal win-rate is multifactorial; one tool moving the needle 5-10% is plausible but should be eval-backed

### 3.7 `/solutions/marketing`

**Strengths:** Kapferer / Aaker / Keller / AARRR / multi-touch attribution references are accurate.

**Gaps:**
- 4 specialist agents missing
- No mention of GA4 connector (which exists!)
- No mention of HubSpot connector (which exists!)
- No mention of GDPR consent banner / CCPA do-not-sell-or-share / EU AI Act Article 50 transparency (the brand-strategy + creative-brief workflows are exactly where Article 50 disclosure obligations bite)
- "0.72 retrieval similarity threshold / 4 maximum expansions / 0.25 recency weighting" — these are too-internal numbers; either explain them in plain language or remove

### 3.8 `/solutions/business`

**Strengths:** APQC / Balanced Scorecard / OKR / Six Sigma / Lean / Theory of Constraints references are accurate; OCC/FFIEC mentions are appropriate for compliance work.

**Gaps:**
- 4 specialist agents missing
- No mention of BambooHR connector (which exists!)
- No mention of SOX 404 (despite naming the SOX framework on finance page — business has the SOX-narrative agent)
- "70-85% optimal utilization target" — not tied to a workflow

---

## 4. `/knowledge-workers` page

**State:** the canonical agent inventory page. Lists all 80 (10 per vertical × 8 verticals).

**The big gap:** lists exactly the original 80 agents. **Zero of the 80 Phase 8 specialist agents appear on this page.**

**Fix:** this page is the single best place to surface all 160 customer-facing agents. Reformat as 8 tabs (one per vertical) and list every agent with its public name + 1-line description + the artifact_type(s) it produces.

---

## 5. `/security` page

**Strengths:**
- Encryption stack accurately described (AES-256 at rest with per-tenant keys, TLS 1.3, field-level encryption)
- 90-day key rotation is accurate
- 30-day data export window matches the DPA + Privacy Policy
- GDPR / CCPA / HIPAA framework references are correct
- Annual penetration testing is appropriate for a pre-SOC-2 stage

**Gaps:**
- **No SOC 2 mention.** Homepage says "SOC 2 Type II in progress." Security page should say the same — currently silent. This is the single biggest sales-cycle gating question for enterprise; can't ignore it.
- **No mention of RLS** (the Postgres row-level-security wall enforced on 57 tenant-scoped tables, with boot-time integrity check). RLS is the strongest tenant-isolation story in enterprise SaaS — telling it costs nothing.
- **No mention of the 4-marker provenance system** in security context — provenance markers are a defense-in-depth audit primitive, not just a UX surface
- **No SOC 1 / SOC 2 / ISO 27001 timeline.** "In progress" is fine; "achieved by Q3 2026" or similar is better
- **No bug-bounty program mention.** Even a $5K-bounty program signals seriousness to security-conscious anchors

**Fix priority:** high.

---

## 6. Legal pages — full audit

### 6.1 `/legal/platform-agreement` — concerns

**Effective date:** February 22, 2026 (recent — good).

**Material concerns:**

| # | Issue | Severity | Suggested fix |
|---|---|---|---|
| L1 | **General liability cap = $250K or 12 months fees.** Below typical enterprise SaaS (which is often 2-3x annual fees with no hard cap, or $1M+). | HIGH | Bump to $1M or 2x fees for Enterprise tier. Keep $250K for Starter/Business. |
| L2 | **Data-breach cap = $500K or 2x annual fees.** Low for tenants storing privileged legal/finance/insurance data. | HIGH | Bump to $5M or 5x fees for Enterprise tier (HIPAA-regulated tenants will demand this). |
| L3 | **Mandatory binding arbitration + class action waiver.** Industry-standard but worth flagging — large enterprise Legal/Finance customers often require carve-outs (e.g. equitable relief, IP claims). | MEDIUM | Add carve-outs for IP claims + injunctive relief. |
| L4 | **30-day amendment notice with no Enterprise-tier negotiation rights below "material change."** | LOW | OK as-is; the Enterprise carve-out exists. Make sure "material change" is defined. |
| L5 | **"Customer owns Artifacts but Cyrenza retains ownership of underlying technology."** Standard. | LOW | OK. |
| L6 | **Broad feedback license — perpetual + irrevocable + royalty-free.** Industry-standard for SaaS but enterprise legal departments will redline. | LOW | OK; expect redline; have a fallback position. |

**Verdict:** the agreement is generally well-structured. The two liability caps are the only real anchor-customer blockers.

### 6.2 `/legal/acceptable-use-policy` — assessment

**Effective date:** February 22, 2026.

Six prohibited-conduct categories enumerated (illegal, harmful, security, resource abuse, data misuse, AI-specific). The AI-specific section is unusually well-developed for an SaaS AUP — explicitly prohibits: AI as sole basis for significant legal/financial/safety decisions, deepfakes/impersonation, weights extraction, training-data extraction, weapons/oppression development.

**One gap:** no explicit prohibition on using Cyrenza outputs to train competing AI models. Industry-standard clause; should add.

### 6.3 `/legal/support-and-service-level-terms` — assessment

**Effective date:** February 22, 2026.

| Item | State |
|---|---|
| Uptime | 99.5% / 99.9% / 99.95% (Starter / Business / Enterprise) — standard for early-stage SaaS |
| Service credits | 10% / 25% / 50% on tiered downtime — standard |
| Support response | Tiered 24h/48h/5BD/10BD (Starter) → 1h/4h/1BD/2BD (Enterprise) — appropriate |
| RTO | 15 minutes — aggressive but feasible |
| RPO | 5 minutes — aggressive but feasible |
| Backup retention | 30 days with cross-region replication — standard |

**Gaps:**
- No specific 24/7 vs business-hours support split — Enterprise should be 24/7 for Critical
- No named-CSM commitment for Enterprise — common ask
- No explicit "no-fault" exclusions list (force majeure, scheduled maintenance windows) — should add for clarity

### 6.4 `/legal/security-addendum` — assessment

**Effective date:** February 22, 2026.

Solid technical detail (AES-256 envelope, TLS 1.3, 90-day rotation, RTO 15m / RPO 5m). Vulnerability remediation timelines are aggressive and appropriate (24h critical / 7d high / 30d medium / 90d low). 48-hour breach notification matches GDPR/state-law minimums.

**Gaps:**
- No SOC 2 / ISO 27001 reference — even saying "in progress" is better than silence
- No penetration test cadence (homepage says "annual" — should be in this addendum)
- No mention of bug-bounty program

### 6.5 `/legal/data-processing-addendum` — assessment

**Effective date:** February 23, 2026.

Standard structure. Controller/Processor/Sub-processor roles defined. All 6 GDPR data subject rights enumerated. CCPA/CPRA + state-law (VCDPA, CPA, CTDPA, UCPA, TDPSA) covered. 30-day post-termination export window matches Privacy Policy.

**Gap:** the Brazil LGPD and Canada PIPEDA references in the Privacy Policy aren't in the DPA. If the DPA is the operative document for B2B contracts, those rights should be enumerated here too.

### 6.6 `/legal/data-transfers-addendum` — assessment

**Effective date:** February 22, 2026.

EU SCCs (Module 2 + 3), UK IDTA, Swiss-recognized SCCs all covered. Transfer Impact Assessment commitment mentioned. Technical safeguards (AES-256 + TLS 1.3) cited.

**Gap:** no mention of LGPD international-transfer mechanism (Brazil's data protection authority requires specific transfer mechanisms — usually SCC equivalents). If the platform takes Brazilian customer data, this matters.

### 6.7 `/legal/privacy` — assessment

**Effective date:** February 22, 2026.

Comprehensive — 6 data categories, 8 sharing destinations, 9 retention periods, GDPR + CCPA + LGPD + PIPEDA rights enumerated with response windows.

**Strong commitment statement:** "We do not sell your personal data. We do not use Customer Data to train our AI models." This is the right line for enterprise.

**Gap:** no children's privacy / COPPA mention — required if the platform is ever used by K-12 / EdTech customers.

### 6.8 `/legal/cookies` — assessment

Adequate. 4 cookie categories, no third-party advertising cookies on platform, JWT bearer tokens for Platform API (not cookies). Standard.

### 6.9 `/legal/ai-policy` — concerns

**Effective date:** February 22, 2026.

8 AI principles + commitments around training, output review, audit logs, transparency. Strong "do not train on Customer Data" language is reinforced.

**Material gap:** **no mention of the EU AI Act.** The EU AI Act came into force in August 2024 with phased application; Article 50 (transparency obligations for AI systems generating synthetic content) is binding from August 2026 — three months from now. Cyrenza is generating synthetic content (artifacts) and has European customers (per the Data Transfers Addendum). The AI Policy must address Article 50 compliance.

**Recommended additions:**
- EU AI Act Article 50 (transparency for AI-generated content)
- EU AI Act Annex III high-risk systems (relevant if the platform is ever used in HR/credit/insurance underwriting decisions — which it is for some agents)
- Colorado AI Act (effective February 2026 — same effective date as the policy itself!) — high-risk AI systems
- New York Local Law 144 (AEDT for hiring decisions — relevant for HR-talent-management agent)

**Fix priority:** high. Anchor pitches to European customers will require Article 50 compliance evidence; this is a 4-week-from-now binding obligation.

### 6.10 `/legal/subprocessors` — assessment

**Last updated:** February 22, 2026.

9 subprocessors named: GCP, Stripe, Auth0, Vertex AI, OpenAI, Anthropic, xAI, PagerDuty. 30-day notice for new subprocessors — meets GDPR + DPA standards.

**Gaps:**
- **Weaviate (the actual vector store the platform uses) is not listed.** Either Weaviate is hosted on GCP (in which case it's covered under the GCP entry but should be called out for clarity), or it's a separate service that needs a dedicated entry.
- **OpenAI is named but the platform uses OpenAI ONLY for embeddings** (text-embedding-3-small) per the codebase — should be qualified as such, since enterprise customers worry about data leakage to a competing AI lab and OpenAI's role here is narrow.
- **No mention of cloud storage provider (GCS / S3 / local).** If GCS is the answer, that's covered under GCP. If S3, then AWS needs to be listed. The codebase has both — clarify which is in production.
- **xAI is listed without explaining what it's used for** — Cyrenza's `cyrenza/llm/registry.py` doesn't reference xAI/Grok. If this entry is preemptive, that's fine, but the table should say "engaged" vs "available" status.

### 6.11 `/legal/law-enforcement-requests` — assessment

Solid commitments: customer notification before disclosure (unless legally prohibited), annual transparency reports, narrow-scope objections, no voluntary disclosure, MLAT-only for foreign requests, no compliance with foreign requests that conflict with US law.

**Strong statement:** "Cyrenza does not voluntarily provide Customer Data to law enforcement or government authorities." This is the right line.

**Gap:** no published transparency report yet. Anchor customers will ask for prior years' reports — even a "no requests received in 2025" line item is valuable.

### 6.12 `/legal` (index) — assessment

Clean four-section index. All 11 sub-pages linked. Effective dates aren't shown on the index — would be useful at-a-glance ("Platform Agreement v2.4 — Feb 22, 2026").

---

## 7. Cross-cutting recommendations (priority-ordered)

### Tier 1 — must fix before Phase 12 anchor pitches

**T1.1.** Update every "80 Knowledge Workers" → "160 Knowledge Workers" + every "10 per vertical" → vertical-specific count.
*Effort:* 1 day (homepage + 8 solution pages + knowledge-workers + footer). *Owner:* frontend.

**T1.2.** Add the 80 Phase 8 specialist agents to the public knowledge-workers page + their respective solution pages.
*Effort:* 2-3 days (per-agent display name + 1-line description × 80 agents). Will need substantive copy. *Owner:* product marketing + frontend.

**T1.3.** Replace `/platform/integrations` Slack/M365/Google Workspace/Salesforce list with the 6 actual connectors (QuickBooks, Clio, GA4, HubSpot, BambooHR, MCP Bridge).
*Effort:* half a day. *Owner:* frontend.

**T1.4.** Replace `/platform/models` "we use leading models" copy with the named tier registry (Claude Opus 4.6 / Sonnet 4.6 / Haiku 4.5, GPT-5.4, Gemini 2.5 Pro, plus tier strategy + fallback story).
*Effort:* half a day. *Owner:* product marketing.

**T1.5.** Add SOC 2 Type II "in progress" + target date language to `/security`. Match homepage. Add ISO 27001 roadmap.
*Effort:* half a day. *Owner:* security + product marketing.

### Tier 2 — must fix before broad GTM ramp

**T2.1.** Rewrite `/platform/records/artifacts` with 295 templates + 9 formats + 8-stage synthesis + 4 named appendices + reviewer + quality gate detail.
*Effort:* 1 day. *Owner:* product marketing.

**T2.2.** Rewrite `/platform/records/sources` as the four-marker provenance showcase (PROV/WEB/FACT/CONSULT).
*Effort:* 1 day. *Owner:* product marketing.

**T2.3.** Rewrite `/platform/records/encyclopedia` as the firm-knowledge moat showcase (auto-indexing, Verification-Before-Denial, [FIRM:...] citations, per-tenant prompt overrides).
*Effort:* 1 day. *Owner:* product marketing.

**T2.4.** Rewrite `/platform/records/vault` with RAG + RLS + byte-budget + encryption envelope detail.
*Effort:* half a day. *Owner:* product marketing.

**T2.5.** Add EU AI Act Article 50 + Colorado AI Act + NYC LL144 references to `/legal/ai-policy`.
*Effort:* 1 day with outside counsel review. *Owner:* legal.

**T2.6.** Bump enterprise liability cap ($250K → $1M+) and data-breach cap ($500K → $5M+) in Platform Agreement Enterprise tier.
*Effort:* 1 day with outside counsel review. *Owner:* legal.

### Tier 3 — useful polish before Q1 2027 GTM ramp

**T3.1.** Rename `/solutions/real-estate` → `/solutions/residential-real-estate` for clarity.
*Effort:* half a day (URL redirect + nav + footer + SEO).

**T3.2.** Add Weaviate as a named subprocessor (or clarify it's covered under GCP).

**T3.3.** Qualify OpenAI subprocessor entry as "embeddings only" to alleviate enterprise data-leakage concerns.

**T3.4.** Add COPPA mention to Privacy Policy (only relevant for K-12 / EdTech expansion).

**T3.5.** Add ABA Model Rule 1.6 + ABA 5.3 references + ethical-wall framework to `/solutions/legal`.

**T3.6.** Add MNPI / Chinese-wall references to `/solutions/finance`.

**T3.7.** Add HIPAA BAA cross-link from `/solutions/insurance` → `/security` + `/legal/data-processing-addendum`.

**T3.8.** Publish first transparency report (even "no law enforcement requests received in 2025") to back the law-enforcement-requests page.

**T3.9.** Add bug-bounty program mention to `/security`.

### Tier 4 — only if eval-backed evidence exists

**T4.1.** Verify (or soften) numeric accuracy claims on solution pages: legal "0.9 faithfulness threshold", insurance "99.9% premium calc precision", CRE "99%+ lease abstraction accuracy", finance "0.95 confidence floor for SEC filings". If a public eval scoreboard backs these, link to it. If not, soften to qualitative language. Otherwise enterprise prospects will challenge them and the platform's credibility takes a hit.
*Effort:* 2-3 days for an eval pass + page updates. *Owner:* eval team + product marketing.

---

## 8. Phase 12 readiness verdict — site copy

**The site copy is the single biggest impediment to Phase 12 anchor demos.** A prospect lands on `/solutions/legal`, sees "10 Knowledge Workers", evaluates against Harvey (which advertises 60+), and concludes Cyrenza is 6x weaker than reality.

The platform reality (post Wave 1-4): 160 customer-facing agents with full create_artifact + firm_knowledge_check + delegate_to_agent + vault_analyze_folder coverage; 1,347 grounded few-shot examples; 295 artifact templates; 9 renderers with named appendices; 4-marker provenance; 57-table RLS; 8-vertical depth.

The site reality: 80 generalist agents, 1-paragraph platform pages, no models named, mismatched integration partners, generic security copy.

**Recommendation:**
- Tier 1 fixes ship Week 1 (5 days)
- Tier 2 fixes ship Weeks 2-3 (5-6 days)
- Then Legal + Finance anchor pitches can happen with a site that doesn't undersell the platform by 50%

Total Tier 1+2 effort: ~2 weeks of focused copy + frontend work + half-day each from legal counsel for the Tier 2 legal updates.

This is the highest-ROI work in the Phase 12 prep cycle outside what's already shipped in Wave 1-4.
