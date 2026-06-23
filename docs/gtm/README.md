# Cyrenza GTM Playbook

This directory holds Cyrenza's go-to-market documentation — pricing,
positioning, anchor-customer hunt artefacts, sales enablement, and
case-study templates. The frontend contractor sources from here for
landing-page + pricing-page content. The user (Darwin) sources from
here for outbound + LOI conversations.

## Directory layout

```
docs/gtm/
├── README.md                          (this file)
├── pricing.md                         (the published /pricing page spec)
├── pricing_internal.md                (sales-internal economics + floor/ceiling)
├── design_partner_program.md          (DP program terms + commitments)
├── pricing_objection_handling.md      (sales objection Q&A)
│
├── coverage_matrices/                 (per-vertical workflow coverage — coming next)
├── roi_calculators/                   (per-vertical ROI calculator specs — coming)
├── anchor_prospects/                  (per-vertical 10-prospect target lists — coming)
├── email_templates/                   (outbound + LOI + quarterly cadence — coming)
├── sales_enablement/                  (elevator pitch, FAQ, battlecards — coming)
├── loi_template.md                    (anchor-customer LOI template — coming)
├── case_study_template.md             (Month-4 pilot case study fill-in-the-blank — coming)
└── anchor_metrics.md                  (per-pilot success metrics + reporting — coming)
```

## Phase 6 deliverables shipping plan

Per the 7-at-10x plan, Phase 6 is sequenced across multiple commits:

| Commit | Files | Status |
|---|---|---|
| 1 | `pricing.md`, `pricing_internal.md`, `design_partner_program.md`, `pricing_objection_handling.md` | shipped |
| 2 | `coverage_matrices/{legal,finance}.md` | next |
| 3 | `coverage_matrices/{insurance,cre,real-estate,consulting,marketing,business}.md` | |
| 4 | `roi_calculators/{8 verticals}.md` | |
| 5 | `anchor_prospects/{8 verticals}.md` + `loi_template.md` + `email_templates/` | |
| 6 | `case_study_template.md` + `sales_enablement/` + `anchor_metrics.md` | |

## Pricing model summary

Cyrenza uses a **4-tier Platform-fee + per-Seat + Run-based** model:

| Tier | Sales motion | Target customer | Annual contract per seat (1 vertical) |
|---|---|---|---|
| **Solo** | Self-serve | Solo professionals, 2-5 person teams | $2,490 |
| **Team** | Self-serve + sales-assisted | Mid-market firms (5-100 seats) | $4,980 |
| **Firm** | Sales-led | Anchor-customer-class (25-500 seats) | $17,928 |
| **Enterprise** | Sales-led + executive | AmLaw / Wall Street class (250+ seats) | $49,800 |

Full pricing in [`pricing.md`](pricing.md).

## Naming conventions

- **Customer-facing** — Use "Cy {Function} & {Variant} Agent" format
  matching what's already on `/solutions/{vertical}` pages.
- **Internal / repo** — Use `agent_id` slugs from YAML
  (`finance-pitchbook-production`).
- Phase 3 sub-specialty agents get the same "Cy" prefix treatment
  in customer-visible coverage matrices. Display-name registry
  ships in `coverage_matrices/`.

## URL paths (canonical)

Match what's deployed at cyrenza.com:

- `/pricing` — single page, all tiers, all verticals
- `/solutions/legal` — Legal vertical solution page
- `/solutions/finance` — Finance vertical
- `/solutions/insurance` — Insurance vertical
- `/solutions/commercial-real-estate` — CRE
- `/solutions/real-estate` — Residential real estate
- `/solutions/consulting` — Consulting
- `/solutions/marketing` — Marketing
- `/solutions/business` — Business operations
- `/compliance/{vertical}` — Public-facing summary of `docs/compliance/{vertical}/`

## Contact

- GTM ownership: CEO (Darwin)
- Pricing decisions: CEO + finance lead
- Design Partner Program: CEO direct
- Frontend contractor: TBD
