# Pricing Objection Handling

**Status:** READY FOR SALES TEAM USE
**Owner:** CEO + VP Sales (when hired)
**Last updated:** 2026-04
**Audience:** Cyrenza sales-team only

This document is the sales-team playbook for handling pricing
objections. Customer-facing answers should be sourced from
[`pricing.md`](pricing.md). Sales-internal economics for negotiation
guidance are in [`pricing_internal.md`](pricing_internal.md). This
document covers the *how do I respond when…?* layer.

**Two ground rules:**

1. **Lead with value, not price.** When pricing comes up early in
   discovery, redirect to value. "Let me understand the problem
   first — pricing makes sense once we've sized the value."
2. **Defend the floor.** The published pricing reflects 65-72% gross
   margin. Don't discount-stack beyond floors in
   [`pricing_internal.md`](pricing_internal.md) without CEO approval.

---

## Cross-tier comparisons

### "Why is Firm 3.6× more expensive than Team?" (per seat, 1 vertical)

Team is $500/seat/month. Firm is $1,800/seat/month — 3.6×.

**Response:**

> Team and Firm are different products for different customers.
> Team is for mid-market firms — same agents, same vertical, but
> the platform layer is shared infrastructure with standard
> support and standard reviewer architecture. Firm is for the AmLaw
> 200 / boutique-IB / regional-fund-class — same agents, but layered
> with **specialist reviewers per archetype** (litigation reviewer
> for litigation work, M&A reviewer for M&A work, etc.), the **full
> Phase 5 compliance pack**, **SOC 1 Type II for ICFR-reliance
> customers**, **HIPAA BAA where needed**, **BYO-VPC inference**,
> **named CSM**, **practitioner-led onboarding**, and **24x5 support
> with named escalation paths**. The 3.6× is paying for those
> capabilities, not for the agents themselves.
>
> If Team meets your needs today, start there. The upgrade path to
> Firm is straightforward when your firm decides those capabilities
> matter.

### "Why is Enterprise 2.8× more expensive than Firm?" (per seat, 1 vertical)

Firm is $1,800/seat/month. Enterprise is $5,000 — 2.8×.

**Response:**

> Enterprise is for AmLaw 50 / Wall Street / Fortune 500-class
> deployments where you need:
>
> - **Dedicated infrastructure** — your tenant runs in single-tenant
>   Postgres, Weaviate, Redis, and inference resources. No noisy-
>   neighbor risk; predictable performance.
> - **Unlimited runs** — no run-cap meter for your power users.
> - **On-premises deployment** — for sovereign / FedRAMP-adjacent
>   requirements.
> - **24x7 support + executive escalation** — including named CEO + CTO sponsorship.
> - **99.95% SLA uptime** — the tightest commitment we offer.
>
> If you don't need dedicated infrastructure, Firm tier delivers the
> same agents + reviewer architecture + compliance pack at a 64% lower
> per-seat price. We typically only see Enterprise as the right fit
> for firms above 250 seats with specific regulatory or operational
> requirements.

### "Why isn't there a 'Free' tier?"

**Response:**

> The Solo tier offers a 14-day free trial that's effectively a free
> starting point. After the trial, $250/seat/month is our entry
> price — calibrated to cover real LLM inference costs (each agent
> task costs us $0.345 in compute) and ensure we can deliver
> production-grade reliability rather than a free-tier-rate-limited
> experience.
>
> We don't offer a permanent free tier because the customers most
> likely to convert to paid pricing are those who derive immediate
> value in a 14-day trial. If you need a longer evaluation, talk to
> sales — for serious mid-market firms we extend trials to 30 days
> with full functionality.

---

## Competitive comparisons

### "Harvey AI is $80-100K/year per attorney. You're $50K. Are you 50% the product?"

**Response:**

> No — we're a different positioning. Harvey is built specifically
> for AmLaw 200 firms (top-200 law firms in the US) at the very top
> of the legal AI market. Cyrenza is a **platform-of-record across 8
> professional-services verticals**, not a single-vertical specialist.
>
> Two important differences:
>
> 1. **Multi-vertical coverage matters more for many firms** than single-
>    vertical depth. If your law firm also has a corporate / business
>    operations team that benefits from the same AI knowledge workers,
>    the Cyrenza all-8-vertical bundle ($44,820/seat/year on Firm)
>    eliminates the need for separate Legal + Finance + Business AI
>    contracts (which would aggregate to $200K+/seat).
>
> 2. **Cyrenza Enterprise tier matches Harvey-class pricing** at
>    $49,800-$119,520/seat/year for top-tier deployments where
>    dedicated infrastructure + on-prem options + executive support
>    matter. We're not 50% the product — we're the right product at
>    the right price for your specific firm size + operational
>    requirements.
>
> If your firm is 250+ attorneys with dedicated-infrastructure
> requirements + multi-vertical use cases, Enterprise tier is the
> like-for-like comparison to Harvey. If you're 50-200 attorneys
> looking for cost-effective vertical depth, Firm tier is the
> choice. Either is materially different from where Harvey is
> priced.

### "Glean is $40/user/month. You're 6× that even on Solo."

**Response:**

> Glean and Cyrenza solve different problems. Glean is **horizontal
> enterprise search + AI assistant** — it indexes your firm's tools
> (Slack, Drive, Salesforce, etc.) and answers questions across them.
> Cyrenza is **vertical-specialist AI agents** that produce
> professional work product (contract reviews, due-diligence memos,
> CMAs, pitchbooks, claims-reserve analyses, etc.).
>
> They're complementary tools, not substitutes. Customers who use
> both: Glean for "where did we discuss the Acme deal?" + Cyrenza
> for "produce the diligence memo on Acme." Different jobs, different
> price points.
>
> The pricing reflects the value:
>
> - Glean ROI: ~10 minutes/day saved per user × $40/month per user
> - Cyrenza ROI: 4-6 hours/week saved per professional × $250/month
>   (Solo) up to $5,000/month (Enterprise) — at $850/hr loaded
>   attorney cost, that's $14K-$20K/month of value at the high end

### "We're already paying for [Lexis / Westlaw / Bloomberg / etc.]. Why add Cyrenza?"

**Response:**

> Lexis / Westlaw / Bloomberg are **content sources** — comprehensive
> databases of cases, statutes, market data, financial information.
> They're essential reference tools.
>
> Cyrenza is **not a content source** — Cyrenza is the **agent layer
> that uses content sources to produce professional work product**. The
> two work together:
>
> - You use Lexis to find a case. Cyrenza writes the case-law-research
>   memo that synthesises 12 cases and produces a litigation strategy
>   recommendation.
> - You use Bloomberg for live market data. Cyrenza writes the
>   pitchbook page incorporating that data with comp-set analysis.
>
> Cyrenza saves the **20-30 hours/week** of professional work that
> sits between "raw data from Lexis / Bloomberg" and "polished
> deliverable for a client." That's a different layer of the stack
> than what your existing reference databases provide.

---

## Run-cap objections

### "What happens if I hit my run cap mid-month? Will I get cut off?"

**Response:**

> No — you don't get cut off. The cap is a soft cap. When you reach
> your monthly allocation:
>
> 1. **Solo + Team customers:** You get an in-product warning at 80%.
>    At 100%, you're prompted to purchase a Run Pack ($375 for 250
>    runs, $1,200 for 1,000, $5,000 for 5,000). Once purchased, you
>    continue uninterrupted. If you decline, you get throttled to
>    1 run/day for the remainder of the month.
> 2. **Firm customers:** Your cap is 1,500 runs/seat/month — designed
>    to be 2-3× a typical heavy attorney's actual usage. We've never
>    seen a Firm-tier customer hit cap. If you do, your CSM proactively
>    discusses Run Pack purchase or tier upgrade.
> 3. **Enterprise customers:** Unlimited (fair-use). No cap enforcement.
>
> The honest answer: **Solo + Team customers occasionally hit cap
> on heavy-use months. Firm customers almost never do. Enterprise
> customers don't.** That's calibrated.

### "1,500 runs/month sounds like a lot — what if we don't use that many?"

**Response:**

> That's intentional. We size Firm allocation generously so power
> users don't hit friction. Most Firm customers use 60-70% of their
> allocation — that's healthy and gives us 30-40% margin headroom
> per seat.
>
> If your team genuinely uses far less, Team tier ($500/seat/month
> with 400 runs/seat/month) is a better fit. We'd rather you start
> there and upgrade later than oversize Firm tier from day one.

### "1 run = 100,000 tokens. What's a 'run' in real-world terms?"

**Response:**

> 100,000 tokens is roughly:
>
> - 5-7 pages of context fed into the agent + the agent's response
> - Equivalent to a medium-complexity contract review (read the
>   contract, produce a 9-dimension findings memo)
> - Equivalent to drafting a single CMA on a residential property
>   (read the comparable-sales data, produce the analysis + price
>   recommendation)
>
> Larger tasks (e.g., a 50-document data-room M&A diligence memo)
> consume 3-5 runs. We round up to the nearest run (conservative
> billing).
>
> For reference: a senior attorney averages 8-15 runs per working
> day. A residential agent averages 3-5 runs per working day. A
> finance analyst averages 10-20 runs per working day. Solo + Team
> caps are calibrated to these patterns.

---

## Vertical + multi-vertical

### "Why is Solo limited to 1 vertical?"

**Response:**

> Solo is the entry tier — it's optimised for solo practitioners and
> 2-5 person teams trying out vertical AI for the first time. We
> intentionally focus the trial / first-purchase decision on a
> single-vertical fit.
>
> If you need 2-3 verticals, Team tier ($500/seat/month) is the
> right fit. It supports up to 3 verticals with combined run
> allocation.
>
> If you need 4-8 verticals, Firm tier ($1,800/seat/month single,
> $4,500/seat/month all-8) is the platform-of-record purchase.
> The all-8 bundle is 60% cheaper than purchasing 8 separate
> single-vertical Firm contracts.

### "Why does adding a 2nd vertical cost $300-1,000/seat/month? Verticals seem like they should be cheaper at margin."

**Response:**

> Each additional vertical brings:
>
> - 10-28 specialist agents (specific to that vertical)
> - Specialist reviewer architecture (vertical + archetype reviewers
>   on Firm tier)
> - Vertical-specific compliance posture (e.g., adding Insurance
>   adds NAIC #670/#673 + HIPAA BAA capability)
> - Per-vertical run allocation increase (typically +200-300 runs
>   per seat per added vertical)
> - Per-vertical connector library (e.g., Legal includes Westlaw +
>   CourtListener + iManage; Finance includes Capital IQ + Bloomberg
>   + Datasite)
>
> At Firm tier the marginal cost per vertical declines as you add
> them ($1,000 for the 2nd, $400 for the 4th, $200 for the 6th, $100
> for the 8th) — exactly because incremental verticals share the
> platform investment. We've designed the curve to reward bundling.

### "We just want Legal. Why pay for the platform fee?"

**Response:**

> The platform fee covers the cross-vertical infrastructure:
>
> - Tenant isolation + RLS + encryption infrastructure
> - SOC 2 Type II + ISO 27001 program maintenance
> - 24x5 (Firm) / 24x7 (Enterprise) support infrastructure
> - Audit-log + governance infrastructure
> - Cross-vertical update + improvement cadence
>
> The platform fee is amortised across your seats. At 50 seats on
> Firm tier with 1 vertical, the platform fee is $50/seat/month —
> negligible relative to the $1,800/seat agent cost.
>
> If you want to compare apples-to-apples to a "no platform fee"
> competitor, the per-seat cost on Firm 1-vertical with annual
> discount is $1,494 (after platform fee amortisation across 100
> seats) — directly comparable.

---

## Compliance + security

### "Are SOC 2 reports + DPA included, or extra?"

**Response:**

> Included on **all tiers** — Solo through Enterprise. The SOC 2 Type II
> report is shared under NDA on request through your account team.
> ISO 27001 certificate is similarly included.
>
> What's tier-specific:
>
> - **SOC 1 Type II Report** — Firm tier: available on request.
>   Enterprise tier: included as standard.
> - **HIPAA BAA** — Firm tier: available on request. Enterprise
>   tier: included as standard.
> - **Custom DPA addendums** — Firm tier: available with sales
>   approval. Enterprise tier: included.
> - **Customer audit rights** — Firm tier: standard SOC report
>   reliance. Enterprise tier: on-site audit available 1×/year.
>
> Our standard MSA + DPA includes 30-day advance notice for material
> subprocessor changes, customer-controlled retention, deletion-on-
> demand, GDPR + CCPA + state-omnibus compliance, and breach
> notification SLA. All of that's part of the contract, not a
> negotiated add-on.

### "We need on-premises deployment. Is that available?"

**Response:**

> Yes — on **Enterprise tier only**. On-prem deployment requires:
>
> - Dedicated infrastructure (your team operates the deployment in
>   your VPC / data center)
> - $50K-$200K activation fee depending on scope (covers our
>   engineering effort to package + harden the on-prem distribution)
> - 90-day deployment timeline minimum
> - Customer-side ops team (Cyrenza handles platform logic; you
>   handle infra ops)
>
> Most Enterprise customers prefer **BYO-VPC inference** — your
> inference (LLM calls) run in your Azure / Vertex AI deployment, but
> the platform itself runs in Cyrenza's managed cloud. That's
> available on both Firm (with a $50K activation fee) and Enterprise
> (included). It addresses the same data-isolation concern at lower
> total cost.

### "Are LLM providers seeing our data?"

**Response:**

> The default model-fallback chain is Anthropic + OpenAI + Google.
> Each provider operates under enterprise-tier contracts that
> contractually prohibit:
>
> - Training on your content (no model fine-tuning, no foundation-
>   model improvement from your data)
> - Long-term retention (typically 30-day abuse-monitoring window
>   only)
> - Data sharing with third parties beyond what's necessary for
>   service delivery
>
> Provider-side terms are documented in our DPA. The full provider
> DPAs are sharable under NDA on request.
>
> If you want zero LLM-provider data exposure, the BYO-VPC inference
> option (Firm + Enterprise) means inference runs in YOUR Azure /
> Vertex AI deployment. The provider sees your data only insofar as
> it's running in your own cloud account.

---

## Discounts + negotiation

### "Can we get a discount for paying upfront for 3 years?"

**Response:**

> The **17% annual discount** is our published multi-year rate. We
> don't discount further for 3-year prepayment — the math doesn't
> work when LLM provider pricing changes annually and we'd need to
> hedge that.
>
> If you sign 3 years upfront with annual billing, you lock in
> **price protection** — your per-seat rate stays at signed price
> for the full 3-year term. That's effectively a discount against
> future price increases.
>
> If you want to pay for 3 years upfront in cash, we can discuss
> a 22-25% upfront discount (vs 17% annual). That's a custom
> negotiation — escalate to sales lead.

### "Our procurement says they expect 20-30% off list."

**Response:**

> Our published pricing already reflects market-competitive rates
> for vertical-specialist AI. We discount in two specific scenarios:
>
> 1. **Annual contract:** 17% off (= 2 months free). Standard.
> 2. **Design Partner Program:** 50% off Year 1 (Firm) / 30% off
>    Year 1 (Enterprise) for customers willing to be a public
>    reference + product-feedback partner.
>
> Beyond these, we don't discount-and-keep-quiet — that creates
> inconsistency across our customer base + erodes trust. If your
> firm is in our anchor-customer-target profile, the Design Partner
> Program is the right path. If you're in a regulated procurement
> process that requires a documented discount, we can structure
> the 17% annual + 5% volume discount on Enterprise into the
> contract — that's 22% effective.

### "We're a non-profit / educational institution. Discount?"

**Response:**

> Yes — non-profit + educational institutions receive an additional
> 20% discount on top of the standard pricing. Combined with annual
> contract (17%) + Design Partner Program (50%, if eligible) the
> stack can reach 67% off list. The 20% non-profit discount applies
> to all tiers.
>
> Approval requires:
>
> - 501(c)(3) status documentation (US) or equivalent international
>   registration
> - Use case is genuinely non-profit / educational (not a non-profit
>   subsidiary of a commercial entity)
>
> Apply through `sales@cyrenza.com` with subject "Non-profit Pricing".

---

## Trial + pilot

### "Can we get a 60 / 90 / 180-day trial?"

**Response:**

> Solo tier ships with a 14-day free trial — no credit card required.
> Team tier extends to 30 days with sales involvement.
>
> Beyond that, we run **scoped pilots** for Firm + Enterprise
> prospects:
>
> - 60-day pilot, paid (typically 50% off prorated annual contract)
> - Specific scope agreed upfront (e.g., 10 attorneys on Legal +
>   Business verticals running 3 named workflows for 60 days)
> - Success criteria defined upfront
> - Conversion path from pilot to multi-year contract pre-agreed
>
> Free trials of 60+ days are not part of our model — at our
> infrastructure costs, a 60-day full-functionality trial costs
> Cyrenza $30K-$200K depending on seat count, and we've found
> that customers who get free 60+ days don't convert at meaningfully
> higher rates than customers who run paid pilots. Paid pilot is the
> alternative.

### "Can we run a parallel evaluation with [competitor]?"

**Response:**

> Yes. We're confident in head-to-head evaluations against any
> competitor. We'll provide:
>
> - Pre-agreed evaluation rubric (so you're comparing the same
>   things)
> - Reference customers in your vertical (where available — anchor
>   customers in your industry will speak to you)
> - SOC 2 Type II + ISO 27001 + pen test reports + compliance pack
>   under NDA
> - 30-day side-by-side trial alongside your competitor evaluation
>   (paid evaluation tier)
>
> What we don't do: free unlimited-time parallel evaluations.
> That's not a model that scales for either side.

---

## Tier upgrade conversations

### "We're outgrowing Solo. What's the path to Team?"

**Response:**

> Self-serve in product. Click "Upgrade to Team" in the admin
> panel, your billing changes effective immediately, you keep your
> data + workspace, you gain access to:
>
> - 2nd + 3rd vertical access
> - SSO + MFA enforcement
> - 5 TB storage (vs 500 GB)
> - 1-year audit log retention
> - 99.5% SLA (vs 99%)
> - Custom integrations support
>
> Per-seat cost goes from $250/month to $500/month. If your team
> hasn't hit those triggers, no need to upgrade.

### "We're outgrowing Team. What does Firm get us?"

**Response:**

> Firm is the **anchor-customer-class purchase**. The 3.6× per-seat
> upgrade gets you:
>
> - All 8 verticals available (vs 3 cap on Team)
> - Run cap goes from 400/seat to 1,500/seat (3.75× headroom for
>   power users)
> - **Specialist reviewer architecture** — your artifacts get
>   reviewed by a vertical + archetype-specific reviewer (e.g.,
>   litigation reviewer for litigation work, M&A reviewer for M&A
>   work)
> - **Phase 5 compliance pack per vertical** under NDA
> - **SOC 1 Type II** for ICFR-reliance customers
> - **HIPAA BAA** for healthcare-adjacent customers
> - **BYO-VPC inference** option
> - **Practitioner-led onboarding** with named domain advisor
> - **Named CSM**
> - **24x5 support + executive escalation**
> - **99.9% SLA uptime**
> - **Quarterly Business Review** with Cyrenza leadership
> - **Custom integrations** (full library)
>
> Most Firm-tier customers also become Design Partner Program
> candidates if they're in our anchor-customer-target profile.

---

## "Is there a discount if…"

Quick-reference for common discount asks. Discount-stacking rules
in [`pricing_internal.md`](pricing_internal.md).

| Customer ask | Yes / No / Maybe |
|---|---|
| Annual contract discount | Yes (17%) — published |
| Multi-year prepay (3-year) cash discount | Maybe (22-25% upfront, custom) |
| Volume discount beyond per-seat curve | No (volume already baked in) |
| Non-profit / educational discount | Yes (20%) — published |
| Founder / startup discount | No (Solo tier is the entry option) |
| Government / FedRAMP discount | Custom (not yet certified) |
| Existing-customer expansion discount | Maybe (5% on existing-tier net new seats, sales discretion) |
| Reference customer discount | Yes (Design Partner Program 50% Y1 / 30% Y1) |
| Press release / case study discount | Stacks with Design Partner — already part of program |
| "Bring your competitor's quote" matching | No — different product, not matching |
| Free trial extension | Sometimes (paid pilot for 30+ days) |
| Risk-free pilot | Yes (60-day paid pilot, scoped) |

---

## Escalation paths

| Situation | Escalate to |
|---|---|
| Customer requesting >20% discount | VP Sales (when hired) → CEO |
| Customer requesting Design Partner status | CEO direct |
| Customer requesting custom commercial terms | CEO + GC (when hired) |
| Customer comparing to Harvey / Hebbia / Legora | Sales lead can handle (this doc) |
| Customer threatening to walk over price | Sales lead can hold; escalate to CEO if price is genuinely the gap |
| Customer with incumbent vendor running parallel eval | Sales lead handles eval scoping; no special discount required |

---

## Closing reminders

- Lead with **value** before price. Discovery first.
- The **published pricing reflects market-competitive rates**. Don't
  apologise for it.
- **17% annual is standard. 50% Design Partner Y1 is the only
  discount above that** without CEO approval.
- **Floor protection matters.** Our gross margins are designed for
  long-term company viability; below-floor discounts hurt every
  future customer + investor conversation.
- **First-call answer to "how much?":** "It depends on your firm
  size + verticals. Let me show you our published pricing — we have
  a transparent four-tier model — then we can talk about which
  tier fits."
