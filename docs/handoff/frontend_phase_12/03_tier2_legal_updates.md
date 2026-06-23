# Tier 2 — Legal Updates

2 items, total ~2 days + outside counsel review. Material liability + AI Act compliance fixes.

**Important:** Both items are draft language for outside counsel to review before merging. The drafts here are starting points — counsel will tighten or restructure. Do NOT ship without sign-off.

---

## T2.5 — `/legal/ai-policy` — add EU AI Act, Colorado AI Act, NYC LL144

**Effort:** 1 day frontend + ~1 week outside counsel review
**Owner:** Outside counsel + Frontend (paste-in after sign-off)

### Why

The current AI Policy (effective February 22, 2026) doesn't cite:

1. **EU AI Act** — Regulation (EU) 2024/1689. Came into force August 2024 with phased application. **Article 50 (transparency obligations for AI systems generating synthetic content) is binding from August 2026** — three months from this audit date. Cyrenza generates synthetic content and has European customers (per the Data Transfers Addendum). **This is a binding legal obligation that must be addressed.**

2. **Colorado AI Act** (Senate Bill 24-205) — effective February 1, 2026 (same effective date as the policy itself). Imposes obligations on developers + deployers of "high-risk AI systems" — systems making consequential decisions about employment, lending, insurance, healthcare, legal services, housing, education, government services. Several Cyrenza Knowledge Workers (HR, credit risk, insurance underwriting, legal advisory, real estate valuation) fall within the high-risk category.

3. **NYC Local Law 144** — Automated Employment Decision Tools regulation. Effective January 2023, enforcement July 2023. Requires bias audits + candidate notification for AEDT systems used in NYC hiring. Cyrenza's `business/hr-talent-management` agent is exactly in scope.

### Recommended additions to `/legal/ai-policy`

Add a new section, "Regulatory framework compliance," after the existing "AI principles" section:

```
Regulatory framework compliance

Cyrenza monitors and adapts the platform to meet evolving AI-specific
regulations across the jurisdictions where our customers operate.

EU AI Act (Regulation (EU) 2024/1689)
Cyrenza's Knowledge Workers generate synthetic content within the
meaning of Article 50 of the EU AI Act. Beginning August 2, 2026,
in accordance with Article 50(2), output produced by Cyrenza Knowledge
Workers is marked as machine-readable and detectable as artificially
generated through embedded provenance markers (PROV / WEB / FACT /
CONSULT) and metadata fields in every artifact. Customer-facing
disclosures, where required by Article 50(4), are presented in the
artifact's audit trail and the deliverable's machine-readable metadata.

Cyrenza's risk-management framework, technical documentation,
cybersecurity, and incident reporting procedures are aligned with the
EU AI Act's general-purpose AI provisions (Articles 53–55) and the
high-risk AI system requirements (Articles 8–15) where applicable to
specific Knowledge Worker workflows. Customers deploying Cyrenza in
high-risk AI use cases as defined in Annex III are responsible for
their own conformity assessment and registration obligations under
Articles 16, 26, and 71.

Colorado AI Act (Senate Bill 24-205)
Several Cyrenza Knowledge Workers may be deployed in workflows that
constitute "high-risk artificial intelligence systems" under the
Colorado AI Act, including but not limited to HR talent management
agents (employment decisions), credit risk agents (lending decisions),
insurance underwriting agents (insurance decisions), and residential
real estate agents (housing decisions). For these uses Cyrenza:
  • Provides documentation enabling deployers to complete their own
    impact assessment (CRS § 6-1-1703(2)).
  • Implements risk-management programs to detect and mitigate
    algorithmic discrimination (CRS § 6-1-1702(2)).
  • Notifies customers of any known and reasonably foreseeable risks
    of algorithmic discrimination identified through the platform's
    eval harness and shadow-test program.
Customer compliance with deployer obligations under CRS § 6-1-1703
remains the customer's responsibility.

NYC Local Law 144 (Automated Employment Decision Tools)
Cyrenza's HR talent management Knowledge Worker, when used in NYC-
based employment decisions for NYC residents, is subject to AEDT
obligations including annual bias audit and candidate notice. Cyrenza
provides:
  • Annual bias audit results in machine-readable form for customers
    operating AEDT-regulated workflows.
  • Sample candidate-notice language consistent with NYC LL144 §§
    20-871(b)(1) and 20-872.
Customers operating AEDTs in NYC remain responsible for performing
or commissioning their own bias audits and providing the candidate
notice required by the law.

Other AI-specific regulations
Cyrenza tracks and adapts to evolving AI-specific frameworks including
the UK AI Regulation White Paper, Singapore's Model AI Governance
Framework, Japan's AI Promotion Act, and emerging US state AI laws
(California AB 2013, Illinois HB 3773, Virginia HB 2154). Material
changes to the platform's regulatory posture are communicated via this
AI Policy with thirty days' notice for material changes.
```

### Definition of done

- Outside counsel has reviewed and approved the language
- The EU AI Act, Colorado AI Act, and NYC LL144 sections are in the published `/legal/ai-policy` page
- The "Effective Date" on the page is updated to reflect the new version
- Cross-references from `/security` and `/legal/data-processing-addendum` to the AI Policy work
- Customer-notice mechanism for material changes (30-day notice) is consistent with how the Platform Agreement handles amendments

### Why this matters

The EU AI Act Article 50 is the single biggest enterprise-anchor blocker among the legal-page audit findings. Any European customer doing serious diligence on Cyrenza in 2026 H2 will ask for evidence of Article 50 compliance. Without this language, the question stalls a deal cycle. With it (and the actual platform-side support — provenance markers + metadata), the answer is "here's the policy commitment + here's how the platform implements it."

The Colorado AI Act and NYC LL144 are smaller-but-real concerns for HR-vertical workflows.

---

## T2.6 — Platform Agreement liability cap bump (Enterprise tier)

**Effort:** 1 day frontend + outside counsel review (estimate 3-5 days)
**Owner:** Outside counsel + Frontend

### Why

The current Platform Agreement (effective February 22, 2026) has these caps:

- **General liability cap:** $250,000 or 12 months' fees (whichever is greater)
- **Data-breach cap:** $500,000 or 2x annual fees (whichever is greater)

For early-stage SaaS, these are within range. **For enterprise customers in legal, finance, insurance** — the verticals Phase 12 anchors are pulled from — these caps are below market and will be redlined or rejected outright in MSA negotiations.

Standard enterprise SaaS liability caps for 2026:

| Tier | General cap | Data-breach cap |
|---|---|---|
| Starter / SMB | $100K-$250K or 12mo fees | $500K-$1M or 2x fees |
| Mid-market | $500K-$1M or 2x fees | $1M-$3M or 3x fees |
| **Enterprise** | **$1M-$5M or 2x-3x fees** | **$5M-$10M or 5x fees** |

A typical AmLaw 100 firm or boutique IB will redline anything below those Enterprise numbers.

### Recommended changes (subject to counsel sign-off)

Section 9 (or wherever Liability is defined). Replace the single tier with a tiered structure:

```
9. Limitation of Liability

Subject to the carve-outs in Section 9.4, the total cumulative liability
of either party arising out of or relating to this Agreement shall not
exceed:

  9.1  General Liability Cap
       (a) Starter Plan: the greater of US$250,000 or fees paid by
           Customer in the twelve (12) months preceding the event
           giving rise to the claim;
       (b) Business Plan: the greater of US$500,000 or two times (2x)
           fees paid by Customer in the twelve (12) months preceding
           the event;
       (c) Enterprise Plan: the greater of US$2,000,000 or two times
           (2x) fees paid by Customer in the twelve (12) months
           preceding the event, OR such amount as may be specified in
           an Order Form executed by both parties.

  9.2  Data Breach Cap
       (a) Starter Plan: the greater of US$500,000 or two times (2x)
           fees paid in the prior twelve months;
       (b) Business Plan: the greater of US$1,500,000 or three times
           (3x) fees paid;
       (c) Enterprise Plan: the greater of US$5,000,000 or five times
           (5x) fees paid, OR such amount as may be specified in an
           Order Form. For Customers handling Personal Health
           Information under a Business Associate Agreement, the cap
           is the greater of US$10,000,000 or seven times (7x) fees
           paid.

  9.4  Carve-outs
       The caps in 9.1 and 9.2 do not apply to:
       (a) liability arising from indemnification obligations under
           Section 10;
       (b) liability arising from gross negligence or wilful
           misconduct;
       (c) liability arising from breach of Confidentiality
           obligations under Section 7;
       (d) Customer's obligation to pay fees due under any Order Form.
```

Add or update Section 10 (Indemnification) to clarify what's carved out:

```
10. Indemnification — Carve-outs from Liability Cap
    Either party's indemnification obligations for third-party claims
    arising from intellectual property infringement, gross negligence,
    wilful misconduct, or breach of Confidentiality obligations are
    not subject to the liability caps in Section 9.
```

### Class action waiver carve-outs

The current Platform Agreement has a mandatory binding arbitration + class action waiver clause. Industry-standard but enterprise legal departments will redline. Add carve-outs:

```
12. Dispute Resolution — Carve-outs from Arbitration
    Notwithstanding Section 12.1, either party may seek:
    (a) Equitable relief (injunction or specific performance) in any
        court of competent jurisdiction without first proceeding to
        arbitration;
    (b) Resolution of intellectual property infringement disputes in
        any court of competent jurisdiction.
```

### Definition of done

- Outside counsel has reviewed the tiered liability structure
- Pricing / Sales has signed off on the cap levels (the higher caps may shift insurance + reinsurance costs)
- Order Form template is updated to reflect the new Enterprise-tier per-customer-negotiation language
- Effective Date on the agreement is updated
- Customers who signed under the prior $250K / $500K caps are NOT automatically migrated to higher caps without re-execution — the higher caps apply to new agreements + Order Form renewals only

### Why this matters

Phase 12 anchor pitches are to AmLaw 100 firms, boutique IBs, regional carriers, regional CRE funds. Every one of them runs MSAs through Legal. Every one of them has standard demand language for $1M+ liability caps and $5M+ data-breach caps for high-risk data. Anchor customers walk away from agreements that don't match their procurement standards.

A $1M-$5M Enterprise general cap brings Cyrenza into the band where MSAs proceed without re-architecting the agreement. Below that, deal velocity halves.

The trade-off is insurance cost — the higher caps require higher coverage on Cyrenza's E&O and cyber-liability policies. That's a real cost; budget for it before signing the agreement update.
