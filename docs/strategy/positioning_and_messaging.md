# Cyrenza — Positioning & Messaging (Commercial Real Estate)

**Status:** PROVISIONAL — placeholder, to firm with the co-founder.
**Date:** 2026-06-20
**Strategy source of truth:** [`docs/CYRENZA_NORTH_STAR.md`](../CYRENZA_NORTH_STAR.md). This is the
tactical positioning/messaging layer beneath it.
**Supersedes:** the 2026-05-06 multi-vertical draft, archived at
[`_archived/positioning_and_messaging_2026-05_pre-cre.md`](_archived/positioning_and_messaging_2026-05_pre-cre.md).

---

## The line (provisional — firm this)

> **Cyrenza is the AI platform for commercial real estate — the verification layer for the deal desk, where every figure in every work product traces to its source.**

Variants to test with the co-founder: *"the AI deal desk for CRE"* · *"verifiable AI for commercial real estate"* · *"the trust layer for CRE deal work."*

## What changed (read first)

The prior draft argued a **multi-vertical** positioning ("8 verticals, 160 agents"). The
2026-06-09 refocus rejected that — *breadth-first, depth-never was the disease* (North Star).
Cyrenza is now **one vertical, fully owned: Commercial Real Estate.** The old draft's
competitive-landscape and proof-architecture *discipline* still applies; its multi-vertical
*thesis* does not. Read it for the analysis, not the strategy.

## What Cyrenza is

The analytical + verification layer for the CRE **deal desk**: underwriting models, rent-roll and
lease abstraction, investment and credit memos, valuation support, deal screening — produced as
**cited work product** where every number resolves to its source (a vault document, a comp, a data
provider) or is visibly flagged. The deliverable *is* the product (services-as-software), and the
deliverable is *trustworthy by construction*.

## The wedge — the open seat

CRE's AI incumbents own adjacent territory: EliseAI (leasing ops), Basis/Juniper (accounting,
admin). **No one owns the deal-desk analytical + verification seat.** That open seat is the
"Harvey-of-CRE" position — a deep vertical product for the people who underwrite, structure, and
decide on deals. Full landscape + citations: [`docs/research/`](../research/).

## Why depth-in-CRE beats breadth

A vertical claim is believed *because* it's vertical — Harvey is credible on legal because Harvey
*only* does legal; Hebbia on finance because it *only* does finance. "Good at 8 verticals" carries
8× the burden of proof and reads as none-deep. One vertical, owned end-to-end, is both more
provable and more defensible. The compounding firm-knowledge moat is also deeper when the corpus is
one firm's CRE deal history, not a thin slice across eight practices.

## The moat (each verifiable in code)

1. **Verification, not just generation.** Deterministic resolution gates check every citation
   against its source at render time — fabricated or unresolvable figures are flagged, not shipped.
   This is the real trust control, *not* LLM self-review.
2. **Compounding firm knowledge.** Every memo auto-indexes into the firm's tenant-scoped corpus;
   the next deal consults the firm's own prior work (Verification-Before-Denial). The platform gets
   better the longer the firm uses it — a moat a horizontal tool can't copy.
3. **Wall-aware at the database layer.** Ethical/Chinese walls enforced via RLS + excluded-entity
   filters at the query level, not the prompt level.

## Pricing — services-as-software

Sell the **work** (the cited memo), not the software — but price it like the vertical leaders, not
like a stripped tool. Value-based **per-seat** (~$500–1k/seat/mo; ~$150–250k blended ACV), the
Harvey/Hebbia/Legora model. SA discounted ~5× off the global premium (SA-proves / global-pays).
Pricing rationale is LOCKED — see the pricing memo + [`docs/research/`](../research/).

## Competitive frame (still accurate from the prior research)

| Player | Vertical | Why it's credible |
|---|---|---|
| Harvey | Legal | legal-only depth; AmLaw logo wall |
| Hebbia | Finance | finance-only depth; $30T-AUM logos |
| AlphaSense | Finance research | 500M+ premium docs |
| Glean | Horizontal enterprise | breadth, generic depth — *not* practitioner-vertical |

**None is CRE-deep at the deal desk.** That is the position Cyrenza is taking.

## Proof architecture — what credibility needs

1. **CRE design-partner logos.** Get the cited memo in front of real CRE buyers and convert 1–3.
2. **The verification demo.** A memo where a fabricated/borrower-stated figure is *caught and
   flagged* — the single strongest artifact for a trust pitch.
3. **An eval scoreboard** on CRE deliverables (the harness exists).
4. **SOC 2** — pin a public date; stop saying "in progress" with no date.

## Objection map (CRE)

| Objection | The honest answer |
|---|---|
| *"Why not a horizontal AI tool?"* | A horizontal tool can't underwrite, abstract a rent roll, or trace a cap-rate assumption to its source. Depth + verification is the product. |
| *"How do I trust the numbers?"* | Every figure resolves to a source at render time or is flagged; show the caught-fabrication demo + the provenance drawer. |
| *"You're small — why you over an incumbent?"* | The incumbents are in leasing ops / accounting, not the deal desk. This seat is open, and the firm-knowledge moat compounds from day one. |
| *"What about our data?"* | Tenant-isolated (RLS), wall-aware, with a path to ZDR / region / single-tenant when a contract requires it (see the data-residency note). |

## Pointers

- Strategy SoT — [`docs/CYRENZA_NORTH_STAR.md`](../CYRENZA_NORTH_STAR.md)
- CRE landscape + AI-thesis research — [`docs/research/`](../research/)
- Infrastructure charter — [`docs/architecture/infrastructure_charter.md`](../architecture/infrastructure_charter.md)
- Data residency / ZDR tiers — [`docs/architecture/data_residency_and_zdr.md`](../architecture/data_residency_and_zdr.md)

---

*Provisional. The line and the messaging are placeholders to sharpen with the co-founder; the
analysis is grounded in the CRE research and the North Star. Firm, then brief the FE/marketing
surface off this.*
