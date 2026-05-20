# Cyrenza — Positioning, Messaging, and the Path to Billions

**Date:** 2026-05-06
**Author:** Backend / strategic synthesis
**Status:** Working draft for Darwin review
**Scope:** What is Cyrenza, what's the message, how does this become a $B business, no bullshit

---

## Why this document exists

A 30-page audit of cyrenza.com surfaced a tactical problem: the site understates the platform by half (80 vs 160 agents) and reads as a placeholder marketing template. We have a fix package shipped (`docs/handoff/frontend_phase_12/`).

But the deeper question — *what is Cyrenza actually selling, and to whom, and why this becomes a multi-billion-dollar business* — wasn't answered by the audit. The audit found copy gaps. Strategy is upstream of copy. This document is the upstream.

This is intentionally not a positioning workshop output ("our brand archetype is the Sage"). It is a structured strategic argument with three parts:

1. **What the competitive landscape actually looks like** — Harvey, Hebbia, Legora, Glean, AlphaSense — what they're claiming, what's working, what's not.
2. **What Cyrenza actually is** — a truthful description of the architecture, the moats, and the gap nobody else is filling.
3. **The path to billions** — three strategic theories, the math underneath each, the proof points needed to make any of them real.

If we get parts 1 and 2 right, part 3 becomes obvious.

---

## Part 1 — The competitive landscape

### The five frames the market is using

I pulled hero copy + product + numerics + customer logos from five sites: Harvey ($3B valuation), Hebbia ($800M+), Legora (recent Series B), Glean ($4B+), AlphaSense ($4B+). Patterns:

| Player | Vertical | Hero | Anchor pitch | Public proof |
|---|---|---|---|---|
| **Harvey** | Legal (expanding to "professional services") | *"Practice Made Perfect"* | Domain AI for law firms; trusted by AmLaw 100 | 100K+ pros, 60 AmLaw 100, 20+ hrs/month, A&O Shearman + KKR + PwC + Bridgewater + Procter & Gamble + Deutsche Telekom |
| **Hebbia** | Finance / institutional | *"AI for Finance — Institutional Intelligence"* | Purpose-built for high-stakes financial decisions | $30T AUM, 200K prompts/day, 1.5B pages, KKR + Morgan Stanley + MetLife + Centerview + Latham |
| **Legora** | Legal | *"Law just got more attractive"* | Collaborative AI for exceptional lawyers (lawyer + AI partnership) | 80% BAHR adoption, 30% use 10x daily, BAHR named only |
| **Glean** | Horizontal enterprise (HR/Eng/Sales/etc.) | *"Work AI that works for all"* | Enterprise Graph that puts company knowledge to work | 93% adoption in 2 yr, 110 hrs/user/year, Plaid + Pinterest + Samsung + Citi + Databricks + Reddit + Canva + Booking.com |
| **AlphaSense** | Finance research / corporate strategy | *"Accelerate your workflow with AI insights you can trust"* | Trusted AI insights backed by 500M+ premium docs + Tegus | 6,500+ enterprise, 500M+ docs, Gartner MQ Leader, Pfizer + Microsoft + JPM + Salesforce |

### Six patterns every leader uses

1. **Aspirational two-line hero.** Headline + sub-headline. No fluff. ("Practice Made Perfect" / "Today's top law firms..."). Doesn't try to explain everything.

2. **Anchor logos above the fold.** Harvey has the strongest set in the market. Hebbia has $30T-AUM logos. AlphaSense has Pfizer + Microsoft + JPM. **None of them lead with a feature list.** They lead with proof of who trusts them.

3. **Numeric proof, not feature claims.** Harvey says 60 AmLaw 100; Hebbia says $30T AUM; Glean says 110 hrs/user/year; AlphaSense says 6,500+ enterprises. These are *trust* numbers, not *capability* numbers. Cyrenza's site has zero of these.

4. **Citations / grounding as table stakes.** Every leader advertises grounded answers, sentence-level citations, audit trails. Cyrenza's four-marker provenance is *more* sophisticated than what competitors advertise — but they're all in this race.

5. **Enterprise sales motion, no public pricing.** Every site has "Request a Demo" / "Contact Sales." None publish pricing. (Implication: Cyrenza's footer link to "Pricing" should either be a real page or removed.)

6. **Single-vertical depth as the brand defense.** When Harvey says "legal AI," lawyers believe it because Harvey *only* does legal. Hebbia is finance. AlphaSense is finance research. Even Legora is legal. **The vertical players have credibility because they're vertical.**

### The white space — what nobody owns

```
                         DEPTH
                          ↑
                          │
         (per-vertical    │
          champion)       │     [WHITE SPACE]
                          │
Harvey ────────●──────────┼──────────────  ← Cyrenza's claim
 Legal-only deep          │   Multi-vertical deep
                          │
Hebbia ────────●──────────┤
 Finance deep             │
                          │
AlphaSense ───●───────────┤
 Finance/research deep    │
                          │
                          │
Legora ───────●───────────┤
 Legal-only deep          │
                          │
─────────────────────────●┼───────────────  → BREADTH
                       Glean
                  Horizontal,
                  any vertical,
                  generic depth
```

**No one is doing multi-vertical at practitioner-grade depth.** Glean is horizontal across departments (HR + Sales + Eng + IT) but not across professional verticals — and it's generic by design. Harvey/Hebbia/AlphaSense are deep but in one vertical only.

This is Cyrenza's claim: **specialist depth in eight verticals from one platform.** The question is whether that claim is provable. (Spoiler: yes, but not by the current website.)

### The two skeptic questions Cyrenza must answer

1. **"Are you actually as good at legal as Harvey?"** A legal partner at an AmLaw 100 firm comparing Cyrenza to Harvey defaults to skepticism — because the burden of proof for "we're as good in 8 verticals" is 8x higher than "we're great in 1." Cyrenza has the architecture to answer this (28 specialist legal agents, 4 archetype reviewers, four-marker provenance) but doesn't yet have the public eval evidence.

2. **"Why would I want one platform across 8 verticals instead of best-of-breed in each?"** This is the buyer's real procurement question. The answer has to be substantive: data flows across verticals, the firm-knowledge moat compounds, multi-practice firms get one contract not eight, the platform-layer features (security, RLS, walls, models) work uniformly. **If the answer is "convenience," it's not enough.**

---

## Part 2 — What Cyrenza actually is

The Wave 1-4 work + Phase 11 audit + Phase 8 verification + the existing codebase tell us what the platform actually is. Strip the marketing. State it plainly.

### The four-layer truth

**Layer 1 — Specialist agents (160 of them).** Not "Knowledge Workers" generically; specific specialists. *legal-ma-due-diligence* drafts diligence memos at the level a partner would expect. *finance-pitchbook-production* generates 28-32 page IB pitchbooks. *insurance-reinsurance-treaty-review* analyzes per-risk XOL treaties. Each one is built from the system prompt up — system prompts include the vocabulary, the regulatory frameworks, the deliverable structure, the failure modes. Phase 8 Tier-1 rewrite shipped this depth on all 178 agents.

**Layer 2 — Quality + provenance discipline (uniform across all 8 verticals).** Every artifact passes through:
- A specialist reviewer agent (system-reviewer-{vertical}-{archetype}, 30+ reviewers in production)
- A quality gate (provenance ≥80%, narrative ratio ≥3x, hedge density ≤30%, per-section word floors)
- A four-marker provenance check (PROV/WEB/FACT/CONSULT — every numeric claim citable)
- An integrity gate (rejects empty / orphan-marker artifacts)
- An auto-indexing pass into the firm's tenant-scoped RAG corpus

This pipeline is *uniform* across verticals. The legal contract review and the finance pitch book and the insurance coverage opinion all run through the same eight-stage synthesis. Quality differentiation is provable end-to-end.

**Layer 3 — Compounding firm knowledge with wall enforcement.** Every artifact a tenant produces auto-indexes into the firm's RAG corpus. Every customer-facing agent runs Verification-Before-Denial against firm history before any categorical claim. Walls (ethical, Chinese, MNPI) are enforced at the database layer via RLS policies + explicit excluded-entity filters — not at the prompt layer where they could leak. The longer a firm uses Cyrenza, the more compounding-value emerges; the firm's prior work is part of the corpus the next workflow consults.

**Layer 4 — Enterprise infrastructure (uniform across all 8 verticals).** Postgres RLS on 57 tenant-scoped tables (refuses boot if any policy missing). Per-tenant AES-256 envelope encryption. Multi-model strategy with Anthropic → OpenAI → Google fallback chain. Per-tenant provider override (BYO-inference for VPC-locked customers). 9 output formats with named appendices. Versioned artifacts with 30-day soft-delete. Connector framework with OAuth + sync engine.

### The architectural moats (four of them, each verifiable)

1. **Specialist-per-workflow, not generalist-per-vertical.** Most "vertical AI" is one model + system-prompt customization. Cyrenza is 160 specialist agents — each with its own system prompt, narration templates, tool routing, few-shot grounding, and reviewer mapping. This is provable in `cyrenza/agents/definitions/`.

2. **Reviewer architecture per artifact archetype.** 30+ specialist reviewer agents (system-reviewer-legal-transactional, system-reviewer-finance-research, system-reviewer-insurance-p_c, etc.) read every artifact before it ships. 3-step lookup: archetype → vertical → generic. No competitor advertises this.

3. **Four-marker provenance with transitive cross-specialist surfacing.** When `legal-real-estate-counsel` consults `legal-tax-counsel` on a Section 1031 question, the consultation's underlying citations surface in the calling agent's appendix via the `[CONSULT:...]` marker. The audit trail is end-to-end. No competitor's citation system handles cross-specialist consultation transparently.

4. **Wall-aware retrieval at the database layer.** RLS + WallRow infrastructure enforces ethical walls + Chinese walls at the query level, not the prompt level. A residential broker cannot retrieve a commercial fund's wall-protected analysis even if it would be relevant. For top-tier law firms + IBs this is *non-negotiable* — Harvey's "secure platform" claims do not include this.

These four are concrete. Each one ties to a specific code path. None of them is theatre. **This is what Cyrenza actually is.** The site copy currently sells almost none of this.

### What Cyrenza is NOT (the honest list)

This matters because anchor customers will ask, and bullshitting backfires.

- **Not a single-vertical leader.** Harvey wins on legal-only depth. Hebbia wins on finance-research-only depth. If a buyer's only need is legal and they have $200K, Harvey is the safer pick today. Cyrenza's claim is multi-vertical or multi-practice — not single-vertical-best.
- **Not a horizontal enterprise platform.** Glean is the multi-department play. Cyrenza is the multi-vertical play (Legal + Finance + Insurance + RE + Consulting + Marketing + Business). Different buyer, different procurement.
- **Not yet anchor-proven.** The site has zero customer logos. Phase 12 anchor pitches haven't closed yet. The "trusted by" proof set Harvey + Hebbia + AlphaSense lead with does not yet exist.
- **Not yet eval-proven.** Phase 8 verification gate #3 produced an internal Legal + Finance baseline vs Harvey/Hebbia/Legora/Glean, but there's no public scoreboard.
- **Not yet SOC 2 attested.** "In progress" is honest but soft.
- **Not the Big Four-replacement story (yet).** A multi-practice professional services firm has 8 practices and might want one platform. But the platform has to be plausibly equal-quality across all 8. Today, depth is real but evidence is private.

Honest about these limits gets us to a credible position. Pretending we're past them gets us nowhere with anchor buyers.

---

## Part 3 — The message

### The hero story (proposed, replaces "8 Verticals. 80 Specialists.")

The current site headline (*"Your AI workforce is researching, modeling, reviewing..."*) is verb-soup that doesn't commit. Below is a candidate hero that commits.

**Option A — Proof-led (recommended for anchor-customer pitch phase):**

> # The platform of record for professional work.
>
> ### 160 AI specialists across 8 verticals. Practitioner-grade depth, citation-by-default, ethical-wall-aware, deployed inside your firm's data.
>
> *— with the customer logo wall directly under, once we have logos*

**Option B — Differentiation-led (recommended once first 3 anchors close):**

> # Specialists, not assistants.
>
> ### One platform. 160 AI specialists. 8 verticals at practitioner-grade depth. Every claim citable. Every artifact reviewed by a vertical specialist. Every byte enforced inside your firm's walls.

**Option C — Vision-led (for press / fundraise):**

> # The institutional memory of professional services.
>
> ### What if every contract review your firm has ever done, every IC memo, every coverage opinion, every CMA, every brand audit — was the corpus your AI specialists drew from? That's Cyrenza. The longer you use it, the better it gets — and never at the cost of compliance.

**Recommendation:** ship A or B for now. Move to C when there's a published case study + customer logo wall to anchor the vision.

### Information architecture (replaces current site structure)

Current site:
- Platform (7 pages, all shallow placeholders)
- Solutions (8 pages, missing 80 agents)
- Knowledge Workers (lists 80, not 160)
- Resources (blog/guides/legal/security)
- Security (decent, no SOC 2 surface)

Proposed restructure:

```
Cyrenza
├── Why Cyrenza  (NEW — the strategic narrative; replaces vague homepage scrolling)
├── Specialists  (replaces "Knowledge Workers"; 160-agent enumerable directory)
│   ├── Legal       (28 specialists)
│   ├── Finance     (30 specialists)
│   ├── Insurance   (26 specialists)
│   ├── CRE         (17 specialists)
│   ├── Residential (14 specialists)
│   ├── Consulting  (17 specialists)
│   ├── Marketing   (14 specialists)
│   └── Business    (14 specialists)
├── How It Works  (NEW — the eight-stage synthesis pipeline + four-marker provenance + reviewer architecture)
├── Platform
│   ├── Sessions
│   ├── Vault       (RAG + RLS + encryption envelope)
│   ├── Artifacts   (295 templates + 9 formats + named appendices)
│   ├── Provenance  (RENAMED from "Sources" — the four-marker showcase)
│   ├── Encyclopedia (the firm-knowledge moat)
│   ├── Models      (named tier strategy + fallback + BYO-inference)
│   ├── Connectors  (RENAMED from "Integrations" — list real ones only)
│   └── Walls       (NEW — ethical/Chinese-wall enforcement showcase)
├── Customers      (NEW — once anchors close; logo wall + per-vertical case studies)
├── Eval           (NEW — the public scoreboard vs Harvey/Hebbia/Legora/Glean)
├── Trust
│   ├── Security    (SOC 2 / ISO 27001 / RLS / encryption)
│   ├── AI Policy   (with EU AI Act compliance posture)
│   └── Compliance  (GDPR / HIPAA / state laws / wall enforcement)
├── Pricing        (publish 3-tier — Starter / Firm / Enterprise — or remove the link)
└── Legal          (current 12-page set — solid)
```

Key moves:
- **Add "Why Cyrenza" as the single-page strategic narrative.** This is the page a sales lead reads first. It tells the multi-vertical depth story plus the four moats.
- **"Specialists" replaces "Knowledge Workers."** Stronger word, more honest, mirrors how competitors are framing.
- **"Provenance" replaces "Sources."** The four-marker system is the moat — it deserves a noun that signals it.
- **"Walls" as a dedicated platform page.** No competitor has this. Talking about it loudly is signal.
- **"Eval" as a dedicated page.** When the public scoreboard ships, it lives here. Until then, a "methodology + roadmap" stub.
- **"Customers" only ships after first 3 anchor logos close.** Empty logo wall is worse than no page.
- **"Pricing" page** — publish the Starter / Firm / Enterprise structure or remove the link.

### The proof architecture — what credibility looks like

This is the critical layer Cyrenza is *missing* relative to every leader. Three categories of proof, in order of importance:

**1. Anchor customer logos.** Harvey wins by leading with A&O Shearman + KKR + PwC. Hebbia wins by leading with $30T AUM. AlphaSense wins by leading with Pfizer + Microsoft + JPM. **Cyrenza must close 2-3 logos per vertical before broad GTM.** Phase 12's whole purpose is this.

Per the 7-at-10x plan: 1 paying anchor per vertical by end of Q4 2026, all 8 by end of Q1 2027. That's 16 anchors in 9 months. If hit, the homepage logo wall is built.

**Tactical:** anchor pricing should accept 40-60% Year-1 discount in exchange for case-study rights + public logo permission + 2-3 reference customer commitments. Document this discipline now; don't negotiate it per-deal.

**2. Public eval scoreboard (vs named competitors).** Harvey doesn't publish evals. Hebbia doesn't publish evals. Legora doesn't publish evals. **Cyrenza should.** Per Phase 8 verification gate #3, the eval harness already runs Cyrenza vs Harvey/Hebbia/Legora/Glean on per-vertical prompts.

Publish a `/eval` page with:
- Per-vertical (Legal / Finance / Insurance / ...) judge-score grid
- N=50 prompts per vertical, monthly re-run
- Methodology: blind judge, 5-dimension ensemble (faithfulness, relevance, structure, citation discipline, vocabulary discipline)
- Specific scores: "Cyrenza Legal vs Harvey: 4.21 vs 4.18 on faithfulness; 4.35 vs 4.10 on citation discipline" — *or* whatever the real numbers are

This is the moat. Competitors can't easily match it because publishing an eval requires having something measurable to publish. Cyrenza has the harness built. Use it.

**3. Numeric proof at the platform level.** Once anchors land, surface trust numbers like the leaders do. Templates:

- "X firms across N verticals trust Cyrenza"
- "Y million artifacts produced under our review architecture"
- "Z hours saved per practitioner per month"
- "%% of firm-knowledge queries resolved with verified prior firm work"
- "%% of artifacts pass our quality gate on first attempt"

Don't fabricate. Once each is real and measurable, surface it. Until then, soft language.

### The objection-handling map

Every anchor pitch will hit these objections. Have answers ready.

| Objection | The honest answer |
|---|---|
| *"Are you actually as good at legal as Harvey?"* | Show the eval scoreboard. If we beat or match Harvey on legal-vertical metrics, lead with that number. If we're behind on a specific dimension (e.g. case-law research), say so and show the dimensions where we lead (citation discipline, audit trail, multi-vertical compounding). |
| *"Why one platform vs best-of-breed in each vertical?"* | Three answers: (a) compounding firm-knowledge across practices, (b) one MSA + one procurement cycle for multi-practice firms, (c) uniform security + walls + encryption. The answer is specifically not "convenience" — it's structural. |
| *"How do you handle MNPI / Chinese-wall / ethical-wall enforcement?"* | "At the database layer, not the prompt layer. RLS + WallRow infrastructure. A residential broker cannot retrieve a commercial fund's analysis even if it would be relevant." This is a unique claim. |
| *"What's your SOC 2 status?"* | Pin a specific Q3/Q4 2026 attestation date publicly. Stop saying "in progress" with no date. |
| *"Where's the data hosted?"* | GCP (default) + per-tenant BYO-inference for Enterprise. Fed/top-5-legal want VPC-locked. Have the answer ready. |
| *"What about hallucinations / wrong citations?"* | The four-marker provenance + orphan sentinel + 80% provenance-coverage gate make this measurable. Show the % of artifacts with full provenance coverage, the % of citation markers that resolve. |
| *"How do we know your AI specialists are actually expert-level?"* | The specialist reviewer architecture (system-reviewer-{vertical}-{archetype}). Every artifact is reviewed by a specialist before it ships. Show the reviewer's verdict on a sample artifact. |
| *"How does this scale to 8 verticals when you have ~50 employees?"* | Honestly: the platform-layer is uniform; per-vertical depth is encoded in agent YAMLs + reviewer YAMLs + template_specs. Adding a vertical is mostly content authoring + practitioner advisor review, not a new architecture. The 7-at-10x plan budgets fractional advisors per vertical — this scales. |

---

## Part 4 — The path to billions (no bullshit)

Three theories of where the money comes from. Each has a TAM math + a proof requirement. Most likely answer: a hybrid of all three.

### Theory 1 — Multi-practice professional services firms

**The buyer:** Big Four (Deloitte, PwC, EY, KPMG) + AmLaw 200 + mid-market PE / IB shops + regional carriers / brokerages. Firms with 3-8 distinct practices that each need AI tools.

**The pitch:** one platform, one MSA, one procurement cycle, eight verticals' worth of specialist depth. Beats buying Harvey for legal + Hebbia for finance + AlphaSense for research + Glean for HR + something else for marketing.

**TAM math:**
- ~6,000 multi-practice professional services firms globally with $50M+ revenue
- $200K-$1M ACV target for mid-tier, $500K-$5M for top tier
- Conservative: 5% penetration in 5 years × $400K avg ACV = **$120M ARR floor**
- Aggressive: 15% penetration × $750K avg ACV = **$675M ARR**
- Plus expansion (per-vertical user-seat growth): 1.5-2x net retention typical for enterprise SaaS

**Proof requirement:** at least one Big Four-tier customer. Without one, the multi-practice story is theoretical.

**Risk:** procurement cycles for multi-practice firms are slow (12-24 months typical). Mid-market expansion (Theory 2) likely lands first.

### Theory 2 — Mid-market vertical depth

**The buyer:** AmLaw 200-1000 firms (Harvey is too expensive); boutique IBs (Hebbia is enterprise-priced); regional insurance carriers; mid-market PE shops; mid-market consulting firms; regional CRE funds; top-200 residential brokerages.

**The pitch:** Cyrenza gives you Harvey-level legal AI + Hebbia-level finance AI + insurance AI + RE AI on one $50K-$200K contract. You can't afford 4 vendors at $50K each. You can afford 1 vendor at $100K. Land-and-expand from there.

**TAM math:**
- ~40,000 mid-market firms across the 8 verticals globally
- $50K-$200K ACV target
- Conservative: 3% penetration × $80K avg = **$96M ARR**
- Aggressive: 8% penetration × $120K avg = **$384M ARR**
- Compounding effect: mid-market firms become referral champions for similar firms in adjacent verticals

**Proof requirement:** 5-10 mid-market reference customers showing real ROI. The eval scoreboard is the gateway — without it, mid-market buyers default to brand-name competitors.

**Risk:** mid-market sales cycles are 90-180 days; CAC is high relative to ACV. Need a strong product-led growth motion (free trial → paid expansion) or efficient SDR-led inbound.

### Theory 3 — Per-vertical category leadership

**The buyer:** anchor customers in each vertical pursued in parallel. Harvey-tier ambition: become the category leader in 2-3 verticals where multi-vertical advantages are hardest to copy.

**The pitch:** Cyrenza is the best legal AI AND the best finance AI AND the best insurance AI — because the platform-layer (specialist reviewers + four-marker provenance + wall-aware retrieval + multi-model strategy) compounds across verticals in ways single-vertical players can't replicate without rebuilding.

**TAM math:**
- ~$200B addressable knowledge-work AI spend across the 8 verticals globally by 2030 (per industry reports)
- 1% of TAM = $2B ARR
- 3% of TAM = $6B ARR
- These are aspirational ceilings; the realistic number depends on which 2-3 verticals Cyrenza wins outright

**Proof requirement:** consistent eval scoreboard wins vs the single-vertical leader in at least 2 verticals over 12+ months. This is the most ambitious path; it requires sustained engineering + practitioner advisor investment.

**Risk:** taking on Harvey + Hebbia + AlphaSense in their home verticals is direct combat. Harvey will respond by going horizontal; Hebbia is already pivoting to AI agents. The window is open today; closes in 18-24 months.

### The synthesis — recommended GTM sequence

```
Year 1 (2026 Q3–Q4)  — ANCHOR
   2 anchors per vertical × 8 = 16 logos
   Per-vertical eval scoreboard published
   Customer-logo wall on homepage
   Mid-market expansion starts late Y1 from anchor referrals

Year 2 (2027)  — MID-MARKET LAND
   Anchor referrals → mid-market customers in same verticals
   Connector partnerships expand (iManage, Argus, Guidewire, MLS)
   Multi-practice (Theory 1) deals start landing — one Big Four-tier or equivalent
   Public eval scoreboard becomes a category-defining artifact

Year 3 (2028)  — MULTI-PRACTICE EXPANSION
   2-3 multi-practice professional services firms close (Theory 1)
   Per-vertical mid-market expansion reaches 50-100 customers
   First per-vertical category leadership claim (Theory 3) becomes plausible

Year 4-5 (2029-2030)  — CATEGORY LEADERSHIP
   $100M+ ARR in 2 of 8 verticals
   "Platform of record" positioning becomes the press narrative
   IPO or strategic acquisition optionality
```

The "billions" outcome lands at the intersection of all three theories. Theory 2 (mid-market) is the volume engine. Theory 1 (multi-practice) is the margin engine. Theory 3 (per-vertical leadership) is the brand engine. Cyrenza needs all three, in roughly that sequence.

### What kills this

Honest list of paths to failure:

1. **Anchor-customer pipeline stalls past Q1 2027.** If we don't have 16 logos by then, the multi-vertical depth claim is unprovable and competitors lap us.
2. **Eval scoreboard never ships publicly.** Without it, "8 verticals at practitioner-grade depth" is marketing, not evidence. Competitors who ship evidence (or just maintain stronger logo walls) win.
3. **Single-vertical players go horizontal first.** Harvey is already adding "professional services." If Harvey + PwC ship a multi-practice play with the AmLaw logo set behind it, Cyrenza's white space narrows.
4. **Quality drift across 160 agents.** The Tier-1 rewrite work + reviewer architecture + eval harness exist to prevent this. They have to actually run weekly. The CI gates have to stay green.
5. **Enterprise-trust gating items don't ship.** SOC 2 Type II + ISO 27001 + named anchor customers + published eval. Without these, deals stall in procurement and the sales cycle becomes 12-18 months instead of 90-180 days.
6. **Frontend doesn't reflect the platform.** This is the Phase 12 work. The handoff package addresses it. Until shipped, every prospect lands on a site that undersells the platform 50%.

### What makes this credible

Honest list of why "to billions" is realistic:

1. **The architecture is real.** 160 agents in production. 295 artifact templates. 4-marker provenance with cross-specialist surfacing. Wall-aware retrieval at the DB layer. Specialist reviewers per archetype. RLS on 57 tables. Tier-1 rewrites complete. This isn't a deck — it's a codebase.
2. **The white space is real.** No one is doing multi-vertical at depth. The first player to credibly own this position has a defensible moat.
3. **The eval harness exists.** Phase 8 verification gate #3 already produced internal numbers. Going public with monthly scoreboards is a content + ops decision, not an engineering one.
4. **The TAM is real.** Knowledge work AI is the largest enterprise AI category. 8 of the largest knowledge-work professions (Legal, Finance, Insurance, CRE, Residential, Consulting, Marketing, Business Operations) are inside Cyrenza's surface. Even modest penetration math gets to $100M ARR.
5. **The anchor pipeline is real.** Per the 7-at-10x plan, the founder + fractional advisors are running 16-anchor outbound. If the conversion rate is 1-in-3, 16 anchors close in 12 months.

---

## Recommendation — what to do with this document

This is a working draft. It has opinions Darwin should agree with, modify, or reject. Three concrete next steps:

**Step 1 (today):** read through. Disagree explicitly with anything that's wrong or that doesn't fit the founder's view of where the company should go. The disagreements will sharpen the strategy more than agreement does.

**Step 2 (this week):** decide which of A/B/C hero options to commit to. Pick one. Brief the FE team to update the homepage hero. The rest of the site update (Phase 12 frontend handoff) is queued — but the hero copy is the signal everything else inherits.

**Step 3 (this month):** turn the proof architecture into a project plan. Three streams:
- **Anchor logos** — close 2 in Q3; close 4 more in Q4. Specific founder-led outbound.
- **Eval scoreboard** — ship `/eval` with per-vertical Cyrenza-vs-named-competitor scores in Q3.
- **SOC 2 attestation** — pin a public date.

If those three streams ship by year-end, the Phase 12 anchor pitches walk into the 2027 sales motion with everything they need. If they don't, this document predicted the failure modes — go re-read the "What kills this" section.

---

**A note on tone.** This document is written in the voice of a colleague who has read the codebase, audited the site, and looked at five competitors carefully. It's deliberately not promotional — promotional writing is what got the current website into its half-the-truth state. The bet is that Darwin can do more with a sharp, opinionated, honest synthesis than with a polished marketing brief.

The path to billions is real. The architecture is real. The white space is real. The work to convert all that into anchor customers + a public eval + the SOC 2 + a properly-sized website is the work. It's executable. We're already executing it.
