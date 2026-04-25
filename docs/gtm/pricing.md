# Cyrenza Pricing — Public `/pricing` Page Spec

This document is the source of truth for the published `/pricing`
page on cyrenza.com. The frontend contractor implements layout +
visual design from this content; copy + numbers live here.

**Status:** READY FOR FRONTEND IMPLEMENTATION
**Owner:** CEO (Darwin)
**Last updated:** 2026-04

---

## Page hero

> ## Pricing built for the work that matters.
>
> Four tiers. Eight verticals. One platform of record for
> professional work. Choose what fits your practice today —
> upgrade as your team grows.

[CTA: **Start free trial**] [CTA: **Talk to Sales**]

---

## Tier comparison

| | **Solo** | **Team** | **Firm** | **Enterprise** |
|---|---|---|---|---|
| **For** | Solo practitioners + 2-5 person teams trying it | Mid-market firms + practices | AmLaw / boutique-IB / regional-fund-class | Top-tier global firms |
| **Sales motion** | Self-serve, credit card | Self-serve + sales-assisted | Sales-led | Sales-led + executive |
| **Seat range** | 1-5 | 5-100 | 25-500 | 250+ |
| **Verticals** | 1 | up to 3 | up to 8 | up to 8 |
| **Platform fee** | $99 / month | $499 / month | $2,499 / month | $4,999 / month |
| **Per-seat (1 vertical)** | $250 / month | $500 / month | $1,800 / month | $5,000 / month |
| **Run allocation per seat** | 200 / month | 400 / month | 1,500 / month | Unlimited (fair-use) |
| **Annual discount** | 17% (= 2 months free) | 17% | 17% | 17% |
| **CTA** | Start free trial | Start free trial | Talk to Sales | Talk to Sales |

---

## Per-vertical pricing — annual contract (with 17% discount applied)

### Single-vertical pricing per seat

| Tier | $/seat/month | $/seat/year (annual contract) |
|---|---|---|
| Solo | $250 | **$2,490** |
| Team | $500 | **$4,980** |
| Firm | $1,800 | **$17,928** |
| Enterprise | $5,000 | **$49,800** |

### Multi-vertical pricing per seat / month

| # verticals | Solo | Team | Firm | Enterprise |
|---|---|---|---|---|
| 1 | $250 | $500 | $1,800 | $5,000 |
| 2 | — | $800 | $2,800 | $7,500 |
| 3 | — | $1,000 | $3,400 | $9,000 |
| 4 | — | — | $3,800 | $10,000 |
| 5 | — | — | $4,100 | $10,800 |
| 6 | — | — | $4,300 | $11,400 |
| 7 | — | — | $4,400 | $11,800 |
| All 8 (bundle) | — | — | $4,500 | $12,000 |

> **The all-8 bundle at Firm tier is $44,820/seat/year** — the platform-of-
> record price for a practitioner who works across all eight verticals.

---

## What's included by tier

### Core platform (all tiers)

- Eight industry verticals' worth of AI Knowledge Workers (subject to tier vertical-cap)
- SSO + MFA enforcement
- Tenant isolation via Postgres RLS
- AES-256 encryption at rest, TLS 1.2+ in transit
- SOC 2 Type II report (under NDA)
- ISO 27001:2022 certificate
- Audit logs (retention varies by tier)
- API access
- 99% baseline SLA uptime
- GDPR + CCPA + state-omnibus consumer rights tooling

### Solo

- 1 vertical at sign-up; vertical switch available with admin approval
- 200 runs/seat/month
- 500 GB storage included; $0.10/GB overage
- Audit log retention: 30 days
- Chat support, business hours
- 99% SLA uptime
- Self-serve credit card billing

### Team

Everything in Solo, plus:

- Up to 3 verticals
- 400 runs/seat/month (1 vertical), 600 (2 verticals), 700 (3 verticals)
- 5 TB storage included; $0.10/GB overage
- Audit log retention: 1 year
- Chat + email support, business hours
- 99.5% SLA uptime
- Custom integrations (limited connector library)
- Annual or monthly billing

### Firm

Everything in Team, plus:

- Up to 8 verticals
- 1,500 runs/seat/month (1 vertical), scaling to 3,000 (all 8)
- 50 TB storage included; $0.05/GB overage
- Audit log retention: 7 years (SOX-ready)
- 24x5 support + named Customer Success Manager
- 99.9% SLA uptime
- Specialist reviewers per archetype (M&A, litigation, IP, P&C, L&H,
  reinsurance, claims, M&A integration, brand, performance, etc.)
- Phase 5 compliance pack (full pack under NDA per vertical)
- SOC 1 Type II report available (for ICFR-reliance customers)
- HIPAA Business Associate Agreement available (L&H, healthcare consulting)
- BYO-VPC inference option (Azure OpenAI / Vertex AI)
- MCP Bridge developer access
- Practitioner-led onboarding (named domain advisor)
- Quarterly Business Review with Cyrenza leadership
- Advanced ethical-wall / Chinese-wall configuration
- Per-tenant firm-knowledge override
- Custom integrations (full connector library)
- Annual security review

### Enterprise

Everything in Firm, plus:

- Unlimited runs (fair-use)
- Unlimited storage (fair-use)
- Audit log retention: unlimited
- 24x7 support + named CSM + executive escalation channel
- 99.95% SLA uptime
- Dedicated infrastructure (single-tenant Postgres + Weaviate + Redis)
- On-premises deployment option
- BYO-VPC inference (included as standard)
- Per-workspace firm-knowledge override
- Custom workflows + custom agent development support
- White-glove onboarding (named CSM + named domain advisor + named CEO sponsor)
- Quarterly executive business review
- Custom MSA + DPA + BAA

---

## Run packs (overage — Solo + Team only)

When you exceed your allocated runs, you can purchase Run Packs.
Firm + Enterprise customers do not have run-cap friction.

| Pack | Runs | Price | $/run |
|---|---|---|---|
| Mini | 250 | $375 | $1.50 |
| Growth | 1,000 | $1,200 | $1.20 |
| Scale | 5,000 | $5,000 | $1.00 |

**One run = one complete agent task execution (up to 100,000 tokens
of model interaction).** Most agent tasks consume 1 run; complex
multi-document tasks may consume 2-3 runs.

---

## Annual discount

**17% off** for an annual contract — the equivalent of 2 months free.
Applies to all tiers.

Quarterly billing also available with a 5% premium over annual list.
Monthly billing is standard at list price.

---

## Design Partner Program (Firm + Enterprise)

If your firm is in our anchor-customer-target profile (AmLaw 200,
boutique IB, mid-market PE, regional CRE fund, regional P&C carrier,
top-200 brokerage, boutique strategy firm, mid-market corp) and is
willing to be a public reference, the **Cyrenza Design Partner Program**
gives you a 50% Year-1 list-price discount in exchange for:

- A case study with public logo within 6 months of go-live
- Public logo permission on cyrenza.com + sales materials
- Up to 4 reference calls with prospective customers in Year 1
- A quarterly product feedback session (1.5h, executive level)
- A public quote available for press release
- 12-month minimum commitment

In return, Cyrenza commits:

- A named Customer Success Manager with relevant practitioner background within 30 days of go-live
- Practitioner-led onboarding by a named domain advisor
- Quarterly Business Review with senior Cyrenza leadership
- First-priority feature-request consideration
- Direct founder access (CEO + CTO) for the duration of Year 1
- Year 2 returns to standard pricing
- Year 3 5% loyalty discount available

> **Apply:** [Talk to Sales](mailto:sales@cyrenza.com?subject=Design%20Partner%20Program%20Inquiry)

Full Design Partner Program terms — including MSA add-on language —
available on request.

---

## Storage

Pooled across the team. Overages charged at $0.10/GB (Solo + Team) or
$0.05/GB (Firm). Enterprise is unlimited (fair-use).

| Tier | Included |
|---|---|
| Solo | 500 GB |
| Team | 5 TB |
| Firm | 50 TB |
| Enterprise | Unlimited (fair-use) |

---

## Frequently asked

### What counts as a "run"?

One run = one complete agent task execution. The cap is calibrated for
typical practitioner usage. A senior attorney generating contracts,
research briefs, and due-diligence memos averages 8-15 runs per working
day on Firm tier — well within the 1,500/month allocation.

For reference:

- Drafting a contract review memo: usually 1 run
- Producing a CMA on a property: usually 1-2 runs
- Producing an M&A due-diligence memo from a 50-doc data room: usually 3-5 runs
- Producing a pitchbook page with comp set: usually 1-2 runs
- Generating a policy / regulatory memo: usually 1 run

### Can I switch verticals mid-contract?

Solo: yes, one-time switch with admin approval. Team / Firm /
Enterprise: yes, additional verticals can be added or removed mid-
contract; pro-rated billing.

### What's "fair-use" on Enterprise unlimited?

Fair-use means no run-cap meter, no storage cap. We monitor for
abnormal usage patterns (5×+ above expected for the seat profile)
and engage the customer's CSM if patterns emerge that suggest a
better tier or use case. We have never throttled or price-changed an
Enterprise customer mid-contract.

### Do you sign a BAA for healthcare-adjacent use?

Yes — on Firm or Enterprise tier. We sign HIPAA Business Associate
Agreements for L&H insurance customers, healthcare consulting firms,
and any other customer for whom Cyrenza is in BA-scope. Available on
request through `hipaa@cyrenza.com`.

### Can I bring my own LLM provider / VPC inference?

Yes — on Firm (available) or Enterprise (included). BYO-VPC means
inference runs in your own Azure OpenAI / Vertex AI deployment.
Documentation: `docs/enterprise/byo-inference.md`.

### What's your discount stacking policy?

The 17% annual discount stacks with Design Partner Program
discounts (50% Y1). Volume discounts are folded into the per-seat
curve already (Firm tier all-8 bundle is 60% off the per-vertical
1×8 list price). Beyond these, custom enterprise commercial terms
are negotiable on Enterprise tier.

### What about non-profit / education pricing?

Non-profit and educational institutions receive an additional 20%
discount on top of standard pricing. Apply at
[non-profit pricing](mailto:sales@cyrenza.com?subject=Non-profit%20Pricing).

### How does termination work?

- Solo + Team: 30-day cancellation, no penalty. Annual contracts
  continue until expiration.
- Firm + Enterprise: termination per MSA. Standard MSA includes
  60-day for-cause and 90-day for-convenience clauses.
- Data export: 30-day window to export all customer content. Deletion
  certified within 30 days thereafter.

### What's your refund policy?

If Cyrenza fails to meet the SLA-uptime guarantee for a billing
period, we credit pro-rated service fees per the SLA terms. Beyond
that, we don't issue refunds for partial-period termination outside
of SLA failure.

### How does pricing change at scale?

The pricing in this table is published list. Beyond Enterprise tier
(very large deployments — 1,000+ seats, all-8 bundle, BYO-VPC at
multi-region scale), commercial terms are negotiated.

### Can I see a SOC 2 / ISO 27001 / pen test report?

Yes — under NDA. Request through your account team or directly via
`security@cyrenza.com`.

---

## Comparison reference (vs alternatives)

> Where Cyrenza sits in the vertical-AI market:

| Tier | Comparable to | Per-seat/yr range |
|---|---|---|
| Cyrenza Solo | Productivity SaaS / consumer AI | $2,490 |
| Cyrenza Team | Vertical SMB SaaS | $4,980 |
| Cyrenza Firm | Vertical-specialist AI (Glean, Hebbia entry-tier) | $17,928 |
| Cyrenza Enterprise | Harvey AI, Legora, Hebbia top-tier | $49,800 |

The all-8-vertical bundle on Firm tier ($44,820/seat/yr) is the
single-platform alternative to running multiple vertical-specific
AI tools (a top-tier Legal AI + a top-tier Finance AI + a top-
tier Insurance AI typically aggregates to $200K+/seat/yr).

---

## Page CTAs

**Primary:**

- [Start free trial] (Solo + Team)
- [Talk to Sales] (Firm + Enterprise)

**Secondary:**

- [Apply for Design Partner Program] → Firm + Enterprise prospects
- [See compliance + security] → links to `/compliance/{customer-vertical}`
- [Read customer stories] → `/customers` (currently empty; populates as anchors land)
- [View ROI calculator] → links to `/solutions/{vertical}#roi`

---

## Footer

> All prices in USD. Pricing is subject to change with 30-day advance
> notice for new contracts; existing contracts honoured at signed
> price for the contract term. Custom commercial terms available on
> Enterprise tier.
>
> [Talk to Sales](mailto:sales@cyrenza.com) · [Security](/security) ·
> [Privacy](/legal/privacy) · [Subprocessors](/subprocessors) ·
> [Terms](/legal/terms) · [Contact](/contact)
