# Cyrenza — Platform & Product Roadmap

**v1, 2026-06-27 — proof-gated**

> **How to read this.** Two roadmaps that share one spine. The **Platform Roadmap** is the engine
> under the hood (verification, data graph, firm-memory, integrations, compliance, scale). The
> **Product Roadmap** is what the customer touches (the deal desk, the concierge, the skills, the
> buyers, the geographies). They are sequenced by **proof-gates, not dates** — no phase begins
> until the prior one is demonstrated. Indicative timing is given for planning, but the gate, not
> the calendar, governs. This is a direct guard against the company's original failure mode:
> breadth-first, depth-never.

---

## The governing principle: advance only on proof

Every phase below states its **proof-gate** — the single observable thing that must be true before
the next phase starts. The roadmaps are deliberately **heavy near-term and thin far-term**: Phase 1
of each is detailed because it is real and imminent; later phases are sketched because their detail
should be earned, not pre-invented. **The hinge for everything is the same:** a first South African
design partner using the deal desk on a real deal and signing the output. Until that exists,
nothing past Phase 1 is funded with engineering time.

---

## Phase 0 — Where we are today (largely complete)

What is **built and proven on a real document** (the Lund Pointe Apartments OM, a real broker
package, run end-to-end on AWS Bedrock this quarter):

- **The verification spine works end-to-end:** extract → retrieve → reason → compute → **rebuild
  the NOI from the rent roll → tie-out → cited synthesis → a real 193KB Word deliverable.** It
  caught a pro-forma overstatement *and* a post-sale tax-reassessment trap the seller's own
  "actual" figures hid.
- **The engine internals:** the agentic pipeline, six-marker provenance, the tie-out / variance
  gate, the adversarial reviewer, synthesis with quality gates, firm-knowledge auto-classification
  (live), RLS multi-tenant isolation.
- **The infrastructure:** all-AWS, Claude on Bedrock, now **tier-aware** (Haiku / Sonnet / Opus per
  task) with synthesis ~3× faster and higher quality after this quarter's fixes.

What is **not yet true** (the honest starting line):
- No paying customer or design partner yet.
- The experience is still a chat + cited-artifact pipeline with specialist agents — **not yet the
  productized deal desk** (one concierge, deal-as-object).
- The vault is files + RAG, **not yet a structured deal-data graph** (units/leases/comps as
  entities).
- No CRE integrations wired (Yardi/ARGUS/LOS), no bank-grade compliance (SOC2), no multi-locale
  overlay, no production front-end walk, no validated pricing.

**Phase 0 proof-gate (CLEARED):** the engine produces a register-grade, cited CRE deliverable from
a real document on production infrastructure.

---

# PLATFORM ROADMAP (the engine)

### Platform Phase 1 — Harden the spine to *signable* &nbsp;·&nbsp; *now → ~8 weeks*
**Goal:** make every deliverable bulletproof enough that a professional signs it without
corrections — the trust gate that the first customer depends on.
**Ships:**
- Guaranteed citation coverage on every numeric claim (close the per-metric-marker gap the
  synthesis-cap fix already softened; measure coverage on real artifacts first).
- A robust, deterministic **tie-out / variance register** (every figure where rent roll ↔ lease ↔
  T-12 ↔ broker headline disagree, with dollar + value-at-cap impact).
- Zero-fabrication enforcement (the resolution gates) proven across a batch of real deals.
- Reviewer depth tuned for CRE underwriting (the specialist reviewers).
**Proof-gate:** an independent CRE professional reviews a Cyrenza deliverable on a real deal and
finds nothing to correct. → unlocks Platform Phase 2.

### Platform Phase 2 — The structured deal-data graph &nbsp;·&nbsp; *post-first-customer*
**Goal:** turn the vault from files into entities — the moat infrastructure.
**Ships:** rent rolls → units (type/rent/lease term); leases → terms (rent/escalations/expiry/
options); deals/comps as first-class objects; cross-document verification on the graph; the firm's
own **private verified comp set** assembled from its deals.
**Proof-gate:** a second deal automatically reconciles against, and cites, the structured data of a
prior deal (the compounding moat goes from mechanism to real). → unlocks Platform Phase 3 & 4.

### Platform Phase 3 — Integrations: consume the stack &nbsp;·&nbsp; *first paying cohort*
**Goal:** meet the data where it lives instead of asking for clean uploads.
**Ships:** ingest Yardi/MRI exports; ARGUS interchange; run alongside the lender's LOS; consume
CoStar where present (and substitute the firm's comp set where absent); the connector framework
extended to CRE sources.
**Proof-gate:** a customer connects a real data source (their Yardi export / LOS) and the desk
works on it unedited. → unlocks lender-side product.

### Platform Phase 4 — Bank-grade compliance & cost &nbsp;·&nbsp; *before first bank*
**Goal:** clear the security and economics bar to sell to lenders/enterprise.
**Ships:** SOC 2, audit trails, data-residency controls, the ethical-wall posture; the model-cost
curve managed (caching, tier routing already live); performance at deal volume.
**Proof-gate:** pass a bank's security/vendor review. → unlocks enterprise/lender GTM.

### Platform Phase 5 — Multi-market overlay &nbsp;·&nbsp; *Track-A / Track-B expansion*
**Goal:** make geographic expansion "add an overlay, not a rebuild."
**Ships:** a thin per-market overlay (valuation standard, lease conventions, currency, tax/
reassessment rules) over the universal spine; locale-correct artifacts (already supported in the
renderer).
**Proof-gate:** a second country goes live by adding an overlay only — no engine rewrite.

---

# PRODUCT ROADMAP (the deal desk)

### Product Phase 1 — The deal-desk MVP: one skill, one buyer &nbsp;·&nbsp; *now → ~8 weeks*
**Goal:** the smallest lovable deal desk — the wedge skill for the easiest first buyer.
**Ships:**
- **The deal as the object:** drop in an OM/rent roll/T-12; one **concierge** surface (no agent
  picking).
- **The hero skill — rebuild-and-verify:** normalized rent roll + reconstructed NOI + tie-out +
  the **variance register** + a cited credit/IC memo.
- Targeted at the **SA acquirer/broker** (the cheapest first door) as a design-partner tool.
**Proof-gate (THE hinge):** an SA design partner runs a real deal through it and signs the output.
→ unlocks everything else.

### Product Phase 2 — The full ~6-skill desk &nbsp;·&nbsp; *post-first-customer*
**Goal:** the complete deal desk behind one concierge.
**Ships:** the six CRE jobs that repeat every deal — normalize rent roll, abstract leases, rebuild
NOI, build the underwriting model, write the memo/IC deck, monitor post-close — all routed by the
concierge, all hanging off the deal object.
**Proof-gate:** a customer runs a deal end-to-end across multiple skills and renews/pays.

### Product Phase 3 — The compounding firm-memory experience &nbsp;·&nbsp; *needs Platform P2*
**Goal:** make the product *this firm's* analyst — the stickiness that becomes the moat.
**Ships:** in-product firm memory — "this 2BR at R829 is below your portfolio's R890 average,"
"you passed a near-identical deal at this cap in March," "your last three deals here underwrote 7%
vacancy; the broker shows 3%."
**Proof-gate:** a customer names the firm-memory as the reason they won't switch.

### Product Phase 4 — Lender-side & multi-buyer &nbsp;·&nbsp; *needs Platform P3/P4*
**Goal:** expand from the acquirer to the credit team — where the budget is.
**Ships:** the credit-committee-grade product (sizing discipline, covenants, stress matrix,
conditions precedent), examiner-grade audit trail, the lender workflow.
**Proof-gate:** an SA bank property-finance desk adopts it for live underwriting.

### Product Phase 5 — Geographic expansion &nbsp;·&nbsp; *Track A then Track B*
**Goal:** repeat the proven product into new markets.
**Ships:** **Track A** — the same desk in CoStar-absent emerging markets (rest of Africa → MEA →
LatAm), each adding only a Platform-P5 overlay. **Track B** — developed-market entry via the
underserved mid-market, on depth and the firm-memory moat, not head-on.
**Proof-gate:** paying customers in a second market.

---

## The interlock (where the two roadmaps depend on each other)

| Product phase | Requires platform |
|---|---|
| P1 deal-desk MVP | P1 signable spine |
| P2 full desk | P1 (+ early P2 graph for cross-checks) |
| P3 firm-memory UX | **P2 structured data graph** |
| P4 lender-side | **P3 integrations + P4 compliance** |
| P5 geographic | **P5 multi-market overlay** |

The dependency that matters most: **the compounding-moat product experience (Product P3) cannot
exist without the structured data graph (Platform P2).** Sequence accordingly — the graph is the
keystone.

---

## Near-term focus & honest risks

**The only thing that matters now is Phase 1 of both roadmaps converging on one outcome:** a
bulletproof, signable deliverable in the hands of a first SA design partner. Platform-P1 (make it
signable) and Product-P1 (make it a deal desk) are the same sprint viewed from two angles.

**Risks the roadmap is built to contain:**
- **Breadth risk** — re-opening later phases (lender-side, geographies, the full skill set) before
  the first-customer gate clears is the original failure mode. The gates exist to forbid it.
- **Proof risk** — if the signable deliverable never lands with a real user, nothing downstream is
  real. This is the focus.
- **Pricing** — still the single biggest unvalidated assumption; to be tested with the first SA
  design partners, not modelled in isolation.
- **Competitive clock** — a crowded, well-funded field (see the market thesis). The answer is depth
  + the compounding moat + uncontested geography, not a feature race.

---

*Compiled for Cyrenza, 2026-06-27. Companion to the CRE Market, Stack & Product thesis
(`docs/research/cyrenza_cre_market_and_product_thesis.pdf`). Phases advance on proof, not date.*
