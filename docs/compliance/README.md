# Cyrenza Compliance Packs

This directory holds the per-vertical compliance + security documentation
customers receive during procurement + ongoing-relationship lifecycle.
Each vertical ships a pack of five documents per the 7-at-10x plan's
Phase 5:

1. **Security questionnaire response bundle** — pre-filled SIG Lite,
   SIG Core, CAIQ (Cloud Security Alliance), and bespoke vertical-
   standard questionnaires (AmLaw security standards, FINRA cyber
   expectations, NAIC Model Regulation 670/673).
2. **Compliance narrative document** — vertical-specific regulatory
   posture, control framework references, and assurance reports.
3. **Data-handling commitment letter** — customer-addressable
   commitment letter with per-vertical regulator mentions.
4. **Incident response plan** — vertical-scoped breach-notification
   procedures with regulator + customer communication timelines.
5. **Model card** — vertical-specific model + data handling disclosure
   including VPC / BYO-inference options and tenant-level controls.

## Directory layout

```
docs/compliance/
├── README.md                    (this file)
├── _shared/
│   ├── platform_security_baseline.md
│   └── standard_model_card.md
├── legal/                       (ABA Model Rule 1.6 + SOC 2 + ISO 27001)
├── finance/                     (FINRA + SOC 1 + SOC 2 + MNPI)
├── insurance/                   (NAIC 670/673 + HIPAA if L&H + state DOI)
├── commercial_real_estate/      (SOC 2 + lender diligence posture)
├── residential_real_estate/     (RESPA + CFPB + GLBA + state real estate)
├── consulting/                  (SOC 2 + client confidentiality)
├── marketing/                   (GDPR + CCPA + EU AI Act Art. 50)
└── business/                    (SOC 2 + SOX awareness + vendor mgmt)
```

## Status + review cadence

Every document in this tree carries a review-status banner at the top.
Possible values:

- **`DRAFT — awaiting outside counsel review`** — Claude-drafted based on
  public-standard frameworks + firm's current control implementation.
  NOT customer-ready until outside counsel has reviewed for legal
  accuracy. Outside-counsel review is gated by the user per plan.
- **`REVIEWED — customer-ready`** — Outside counsel has reviewed +
  cleared the document for customer distribution. Bears review date +
  reviewing firm reference.
- **`STALE — re-review required`** — Document is past its 12-month
  freshness window or a material framework change has occurred.
  Regenerate + re-review.

Freshness policy — 12 months maximum between reviews. Material
framework changes (new regulatory guidance, new SOC report period,
new tenant-facing feature affecting controls) trigger immediate
re-review regardless of age.

## Sequencing (per T-AE plan)

Plan Phase 5 ships packs in the order driven by anchor-customer
acquisition sequence:

1. **Legal** (Weeks 12-14) — unlocks AmLaw anchor conversations.
2. **Finance** (Weeks 14-16) — unlocks boutique-IB + mid-market-PE.
3. **Insurance** (Weeks 16-18) — unlocks regional P&C carrier.
4. **CRE** (Weeks 18-20) — unlocks regional CRE fund.
5. **Residential** (Weeks 20-22) — unlocks top-200 brokerage.
6. **Consulting** (Weeks 22-24) — unlocks boutique strategy firm.
7. **Business ops** (Weeks 24-26) — unlocks mid-market corp.
8. **Marketing** (Weeks 26-28) — slacked, lighter scope.

## Referenced assurance artifacts (not in this tree)

The compliance packs reference (but do not contain) the following
live assurance artifacts, which are issued by third parties +
refreshed on their own cadences:

- SOC 2 Type II Report (annual, issued by CPA firm)
- SOC 1 Type II Report (annual, required for Finance-vertical
  customers whose auditors rely on Cyrenza ICFR-relevant controls)
- ISO 27001:2022 Certificate + Statement of Applicability (3-year
  certification cycle with annual surveillance)
- Penetration Test Report (annual, issued by independent red-team)
- Cyber liability insurance certificate of insurance
- DORA-equivalent operational-resilience testing (EU regulated
  customers as applicable)

These artifacts are distributed under NDA through sales / legal
channels, not checked into this repository.
