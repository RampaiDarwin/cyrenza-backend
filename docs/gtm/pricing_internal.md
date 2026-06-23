# Cyrenza Pricing — Internal Economics + Sales Guidance

**Audience:** Sales team, exec team, finance — internal only.
**Status:** READY FOR INTERNAL USE
**Owner:** CEO + finance lead
**Last updated:** 2026-04

This document is the sales-internal companion to the published
[`pricing.md`](pricing.md). It covers cost structure, margin analysis,
sales floors/ceilings, discount-stacking rules, and tier-upgrade
guidance — content that does not belong on the public page.

**Do not share externally.** Customer-facing answers come from
[`pricing.md`](pricing.md) and
[`pricing_objection_handling.md`](pricing_objection_handling.md).

---

## 1. Unit economics

### Cost constants (per [internal pricing model])

| Cost component | Value |
|---|---|
| Cost per run (LLM + infra average) | $0.345 |
| Cost per user (infra) | $5.25 / month |
| Cost per organisation (base) | $40.00 / month |
| Cost per GB storage | $0.03 / month |
| Dedicated infrastructure cost (Enterprise) | $1,500 / month per tenant |

### Per-seat monthly cost basis (at 100% run-utilisation — worst case)

| Tier | Run cost (allocation × $0.345) | User infra | Per-seat full-util cost |
|---|---|---|---|
| Solo | 200 × $0.345 = $69.00 | $5.25 | **$74.25** |
| Team | 400 × $0.345 = $138.00 | $5.25 | **$143.25** |
| Firm | 1,500 × $0.345 = $517.50 | $5.25 | **$522.75** |
| Enterprise | ~2,000 × $0.345 = $690 (estimated avg) | $5.25 | **~$695.25** |

Plus **$40/month org base cost** — distributed across all seats in the
tenant. Storage cost typically <$5/month for SMB, <$50/month for
Team, <$300/month for Firm.

### Realistic utilisation (for margin modelling)

Most customers use 40-70% of run allocation. Power users (heavy
attorneys, top-bucket analysts) hit 70-90%. Use 60% as the modelling
default for pipeline forecasting; use 100% for floor-margin analysis.

| Tier | Realistic util | Realistic per-seat cost |
|---|---|---|
| Solo | 50% (100 runs) | $40 |
| Team | 60% (240 runs) | $88 |
| Firm | 70% (1,050 runs) | $367 |
| Enterprise | ~50% of "fair-use 2,000" (1,000 runs) | $350 |

---

## 2. Margin analysis at list price (1 vertical)

### Per-seat gross margin at full + realistic utilisation

| Tier | $/seat/yr (annual) | $/seat/mo (annual) | Cost @ 100% util | Cost @ realistic util | Margin @ 100% | Margin @ realistic |
|---|---|---|---|---|---|---|
| Solo | $2,490 | $208 | $74.25 | $40 | **64%** | **81%** |
| Team | $4,980 | $415 | $143.25 | $88 | **65%** | **79%** |
| Firm | $17,928 | $1,494 | $522.75 | $367 | **65%** | **75%** |
| Enterprise | $49,800 | $4,150 | $695.25 + $1,500 dedicated infra (per tenant amortised) | $350 + dedicated | **>80%** | **>85%** |

### Per-seat gross margin at all-8 bundle (Firm + Enterprise)

| Tier | $/seat/yr (bundle, annual) | $/seat/mo | Run allocation @ all-8 | Cost @ 100% util | Margin @ 100% |
|---|---|---|---|---|---|
| Firm | $44,820 | $3,735 | 3,000 runs/seat/mo | 3,000 × $0.345 + $5.25 = $1,040 | **72%** |
| Enterprise | $119,520 | $9,960 | unlimited (cap at ~5,000 effective) | 5,000 × $0.345 + $5.25 = $1,730 | **83%** |

### Margin at Design Partner Y1 (50% off list)

| Tier | List $/seat/yr | DP-Y1 $/seat/yr | Cost @ 100% util | DP-Y1 Margin @ 100% | DP-Y1 Margin @ realistic |
|---|---|---|---|---|---|
| Firm (1 vertical) | $17,928 | $8,964 | $522.75 × 12 = $6,273 | **30%** | **51%** |
| Firm (all-8) | $44,820 | $22,410 | $1,040 × 12 = $12,480 | **44%** | **65%** |
| Enterprise (1 vertical) | $49,800 | $24,900 | $695.25 × 12 + dedicated = ~$26,343 | **<5%** (effectively breakeven) | **40%** |

> **Key insight:** Enterprise-tier Design Partner economics are tight
> — single-vertical Enterprise DP-Y1 margin approaches breakeven at
> 100% utilisation. **Recommended:** Enterprise tier DP discount is
> 30%, not 50% — preserves meaningful margin while still delivering
> a real anchor benefit.
>
> **Firm-tier Design Partner economics** are healthy — 30-65% margin
> depending on vertical mix and utilisation. Standard 50% Y1 discount
> applies.

---

## 3. Annual recurring revenue scenarios (sales pipeline)

### Sample customer ARR — list price, 1 vertical (annual contract)

| Customer profile | Tier | Seats | List Annual Contract | Per-seat/yr |
|---|---|---|---|---|
| 2-attorney firm | Solo | 2 | $5,964 | $2,982 |
| 25-attorney mid-law firm | Team | 25 | $129,470 | $5,179 |
| 50-attorney firm at top of Team | Team | 50 | $253,966 | $5,079 |
| 30-attorney IP boutique | Firm | 30 | $562,728 | $18,757 |
| 150-attorney AmLaw 200 | Firm | 150 | $2,712,966 | $18,086 |
| 400-attorney AmLaw 100 | Firm | 400 | $7,191,866 | $17,980 |
| 1,200-attorney AmLaw 50 | Enterprise | 1,200 | $59,769,790 | $49,808 |

### Same customers under Design Partner Y1

| Customer profile | Tier | DP-Y1 ARR | DP-Y1 Per-seat/yr |
|---|---|---|---|
| 30-attorney IP boutique | Firm | $281,364 | $9,378 |
| 150-attorney AmLaw 200 | Firm | $1,356,483 | $9,043 |
| 400-attorney AmLaw 100 | Firm | $3,595,933 | $8,990 |
| 1,200-attorney AmLaw 50 | Enterprise (DP-Y1 30% off) | $41,838,853 | $34,866 |

### Y2 ARR uplift (post Design Partner Y1 → standard pricing)

Customer Y1 → Y2 ARR transition:

- Y1 at DP discount: lower than list
- Y2 reverts to standard pricing (full list)
- Typical anchor-customer expansion: 30% net seat growth Y1 → Y2

| Customer profile | Y1 DP-Y1 ARR | Y2 standard ARR (no expansion) | Y2 standard ARR (+30% expansion) |
|---|---|---|---|
| 30-attorney IP boutique | $281,364 | $562,728 | $731,546 |
| 150-attorney AmLaw 200 | $1,356,483 | $2,712,966 | $3,526,856 |
| 400-attorney AmLaw 100 | $3,595,933 | $7,191,866 | $9,349,426 |

---

## 4. Sales floor + ceiling (negotiation guidance)

### Hard floors (do not go below without CEO approval)

| Tier | Floor per seat/yr | Notes |
|---|---|---|
| Solo | $2,490 | List = floor (no negotiation; self-serve) |
| Team | $4,500 / seat/yr | ~10% below list ($4,980) |
| Firm | $14,000 / seat/yr (1 vertical) | DP-Y1 floor; for non-DP, hold at list |
| Firm (all-8) | $35,000 / seat/yr | DP-Y1 floor on bundle |
| Enterprise | $35,000 / seat/yr (1 vertical) | DP-Y1 floor; non-DP hold at list |
| Enterprise (all-8) | $90,000 / seat/yr | DP-Y1 floor on bundle |

### Approval thresholds

| Discount | Approval required |
|---|---|
| 0-10% (within annual + volume curve) | AE/CSM autonomous |
| 10-20% (custom volume tier) | VP Sales |
| 20-50% Design Partner | CEO approval (Design Partner Program form) |
| >50% | CEO + CFO joint |

### What's negotiable

- **Verticals** — adding / removing during contract is free (pro-rated).
- **Run allocation overflow** — willingness to bundle 1 free Run Pack/quarter for Firm-tier customers as good-faith.
- **Storage allocation** — willingness to add 2× free storage for Firm
  customers requesting (cost ~$1/GB/yr to us).
- **SLA uplift** — Firm tier 99.9% can be uplifted to 99.95% at +20% on
  platform fee.
- **Custom integrations** — Enterprise can prepay scope-of-work for
  custom connector at $50K-$200K depending on scope.

### What's NOT negotiable

- Per-seat list price below the floors above.
- Tier features (e.g., Solo customer can't get Firm-tier specialist
  reviewers without upgrading).
- Free Run Packs unless explicitly approved as part of negotiation.
- Compliance pack delivery (delivered as-published; no customisation
  except on Enterprise).
- BYO-VPC inference at Firm tier without paying the $50K activation
  fee (covers our Azure / Vertex setup + integration testing).

---

## 5. Tier upgrade pathways

### Solo → Team

Trigger:

- Seat count exceeds 5
- Customer requests 2nd vertical
- Customer asks for SSO (becomes available at Team)
- Customer hits run-cap repeatedly (>2 overage packs/month)

Upgrade path: Self-serve in product. No sales involvement required.

### Team → Firm

Trigger:

- Seat count exceeds 100
- Customer requests 4th vertical
- Customer asks for specialist reviewer / archetype reviewer
- Customer asks for SOC 1 Type II / HIPAA BAA / BYO-VPC
- Customer asks for compliance pack
- Customer in anchor-customer-target profile (irrespective of seats)

Upgrade path: Sales-led conversation. Pre-Firm onboarding includes
named CSM, advisor introduction, scoped pilot.

### Firm → Enterprise

Trigger:

- Seat count exceeds 500
- Customer requests dedicated infrastructure
- Customer requests on-premises deployment
- Customer is in regulated environment requiring custom MSA / DPA
- Customer is FedRAMP-adjacent / sovereign requirements

Upgrade path: Sales + executive-led. Custom MSA + DPA + BAA + SLA.

---

## 6. Discount stacking rules

| Discount | Stacks with |
|---|---|
| 17% annual contract | All tiers, all other discounts |
| 5% Year-3 loyalty (Design Partner Y3) | Standard pricing returns Y2; loyalty discount Y3 |
| 50% Design Partner Y1 (Firm) | Stacks with annual; standard returns Y2 |
| 30% Design Partner Y1 (Enterprise) | Stacks with annual; standard returns Y2 |
| 20% non-profit / education | Stacks with annual + DP if eligible |
| Volume-tier discount | Already folded into per-seat curve; no additional |
| Custom Enterprise commercial terms | Negotiated case-by-case |

**Maximum stack:** Annual (17%) + DP-Y1 (50%) + Non-profit (20%) =
**67% off list** = floor-of-floor pricing. Reserved for genuine non-
profit anchor partners with CEO approval.

---

## 7. Cohort modelling — anchor customer cohort (per plan)

The plan's 7-anchor target, all on Firm tier (Enterprise tier reserved
for very large customers post-anchor traction):

| Vertical | Anchor profile | Seats | Y1 DP-Y1 ARR | Y2 standard ARR |
|---|---|---|---|---|
| Legal | 150-attorney AmLaw 200 | 150 | $1,356,483 | $2,712,966 |
| Finance | 75-person boutique IB | 75 | $684,745 | $1,369,490 |
| Insurance | 250-person regional P&C | 250 | $2,253,445 | $4,506,890 |
| CRE | 120-person regional fund | 120 | $1,088,085 | $2,176,170 |
| Residential | 350-agent top-200 brokerage | 350 | $3,149,845 | $6,299,690 |
| Consulting | 180-person boutique strategy firm | 180 | $1,625,945 | $3,251,890 |
| Business | 250-person mid-cap corp ops | 250 | $2,253,445 | $4,506,890 |
| **TOTAL Y1** | | **1,375 seats** | **$12,411,993** | |
| **TOTAL Y2** | | | | **$24,823,986** |

Plus 30% net seat growth Y2 typical for anchor customers:

- Y2 expansion ARR: ~$32,271,182 from anchor cohort alone

This is the math justifying the pricing model. Anchor cohort
generates ~$12.4M Y1 cash + ~$32M Y2 cash, plus produces the case
studies that unlock the next 50-100 customers at full price.

---

## 8. Cost-of-anchor analysis

### What does each anchor "cost" Cyrenza in lost revenue?

| Anchor | List ARR | DP-Y1 ARR | Foregone Y1 revenue |
|---|---|---|---|
| Legal AmLaw 200 (150 seats) | $2,712,966 | $1,356,483 | -$1,356,483 |
| Finance boutique IB (75 seats) | $1,369,490 | $684,745 | -$684,745 |
| Insurance regional carrier (250) | $4,506,890 | $2,253,445 | -$2,253,445 |
| CRE regional fund (120) | $2,176,170 | $1,088,085 | -$1,088,085 |
| Residential top-200 (350) | $6,299,690 | $3,149,845 | -$3,149,845 |
| Consulting boutique (180) | $3,251,890 | $1,625,945 | -$1,625,945 |
| Business mid-cap (250) | $4,506,890 | $2,253,445 | -$2,253,445 |
| **Total foregone Y1** | **$24,823,986** | **$12,411,993** | **-$12,411,993** |

Foregone $12.4M is the "investment" in anchor customer cohort. Returns:

- 7 case studies + 7 logos
- 28 reference calls (4 per anchor)
- 7 quarterly product feedback sessions × 4 per year = 28 senior-
  practitioner feedback meetings
- Y2-Y3 cumulative pricing returning to standard = $24-32M Y2 ARR
  + Y3 with 30% expansion = $42M+ ARR

ROI on anchor investment = 250-300%+ in Y2 alone.

---

## 9. Pricing review cadence

- **Quarterly** — review competitor pricing changes, gross margin trend,
  customer-feedback on pricing perception. Adjust within published
  pricing only with 30-day customer notice.
- **Annual** — major pricing review with possible tier restructure or
  significant price changes. New contracts after change-effective date;
  existing contracts honoured at signed price.
- **Event-triggered** — material change in LLM provider pricing, major
  competitive move, new vertical addition. Out-of-cycle review.

Internal-only CEO + CFO review cadence. Recorded in
`pricing_review_log.md` (not yet created — to come with first review).

---

## 10. Internal-only contact

- Pricing decisions: CEO (Darwin) + finance lead
- Sales floor approvals: VP Sales (when hired) + CEO
- Design Partner approvals: CEO direct
- Custom Enterprise commercial terms: CEO + GC (when hired) + finance lead
