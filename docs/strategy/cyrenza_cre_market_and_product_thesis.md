# Cyrenza: The CRE Market, the Stack, and What We Become

> **Historical market research:** This document does not control the current
> company definition, initial target client, first design-partner assignment,
> or external claims. Those decisions were locked on 24 August 2026 in
> [`cyrenza_company_decisions_2026-08-24.md`](./cyrenza_company_decisions_2026-08-24.md).

**A strategy & market paper — v2, 2026-06-27**

> **Sourcing & confidence note.** This paper combines three research passes plus domain
> knowledge. (1) The **Cadastral/Legora** acquisition and funding facts are independently
> verified (3 of 3 adversarial votes). (2) **Competitor product/positioning profiles** (Aloan,
> LenderBox, Blooma, Leni, RealQuant, RedIQ, Clik, Primer, Built AI, Archer, IntellCRE, Prophia)
> are drawn from the companies' **own primary sources**; treat them as *"what each says about
> itself,"* accurate to the source but not independently audited. (3) **Market-size, funding, and
> data-stack facts** (CoStar, ARGUS, Yardi, MRI, RealPage, Dealpath, VTS, CompStak, market
> sizing, SA/emerging markets) are from focused, cited searches. Market-size figures vary widely
> by source and are directional, not precise. Uncertain items are flagged inline. **One item
> unresolved:** a CRE company named **"Basis"** could not be confirmed in two searches — the name
> collides with an accounting-AI firm and a CRE term; needs founder clarification.

---

## Executive summary

The first version of this paper made one mistake worth correcting up front: it treated South
Africa as the answer. **South Africa is the wedge, not the destination.** The destination is the
global market — that is where the willingness-to-pay is, and Cyrenza has to get there. This
version is built around that.

Five findings frame everything:

1. **CRE is not one market — it is at least three buyers** (acquirer/broker, lender's credit
   team, owner/asset-manager), and the funded AI players have each picked one.
2. **The underwriting-AI category is crowded and well-capitalized.** Beyond the lender cluster
   (Aloan, LenderBox, RealQuant, Blooma), there is a long bench on the acquisition/modeling side
   (Clik.ai, Primer, Built AI, Archer, IntellCRE, Cactus, RedIQ, Leni, Cadastral). PropTech took
   **$16.7B of funding in 2025 (+68% YoY)**, AI-proptech growing ~42%/yr. Cyrenza cannot win as
   *"another AI underwriter."*
3. **The data/software world is a four-layer stack** Cyrenza mostly *integrates*, not competes
   with — CoStar/ARGUS/Yardi are rails, not rivals.
4. **"Verification" as a slogan is crowded; verification as *depth* is not.** The field *extracts
   and cites*; Cyrenza *rebuilds and catches* (it reconstructed an NOI and flagged a post-sale tax
   trap the seller's own "actual" figures hid). And the industry's own stated blocker is trust —
   *"adoption rises, trust lags."* The market wants depth; the field is shipping extraction.
5. **CoStar is going global and going AI**, strong across US/Canada/UK/France and expanding into
   Germany/Spain/Australia. So the "no incumbent" opening exists only in **genuinely emerging
   markets** — not Western Europe.

**The thesis.** Cyrenza is a **deal desk with verification as the spine and the firm's own
compounding deal-data and underwriting memory as the moat.** It wins globally on **two tracks**:

- **Track A — Emerging markets (CoStar-absent):** SA → the rest of Africa → MEA → LatAm. Repeat the
  wedge where no incumbent exists, the data is messiest, and seed capital goes furthest. Build the
  verified-comp layer that doesn't exist anywhere else. This is a large business hiding in the
  long tail the US incumbents ignore.
- **Track B — Developed markets (CoStar + the crowd present):** enter on **depth** (rebuild-and-
  catch, not extract-and-cite), the **compounding firm-memory moat** (which *no one* claims), and
  the **underserved mid-market** (too small for ARGUS/CoStar, ignored by the institutional-focused
  crowd). This is where the premium willingness-to-pay lives.

The compounding moat is the global flywheel: **every market's deals build that market's verified
comp set,** and in aggregate Cyrenza becomes the trust-and-data layer for the four-fifths of the
world's CRE that CoStar was never built to serve — plus the depth layer everywhere. **No pivot:
same company, same engine, one shape (the deal desk), pointed at the world.**

---

## Part I — How CRE work actually gets done

CRE is a set of distinct jobs done by distinct people; an AI product must choose whose day it
changes.

**The buyers:**
- **Acquirer / broker** — buy or sell a building; decide if the price is fair and get a lender to
  fund it. Lives in the **OM, rent roll, T-12, Excel model**.
- **Lender's credit team** — decide whether to lend; make sure the asset earns what the seller
  claims. Lives in the same docs plus **loan docs, appraisals, sponsor financials**; produces a
  **credit memo**.
- **Owner / asset-manager** — track portfolio performance; lives in the **operations system** and
  reporting.
- **Lawyers (adjacent)** — title, leases, contracts (Legora/Cadastral's turf).

**The lifecycle:** sourcing → screen → **underwrite (rebuild NOI, model, value)** → **debt/credit**
→ due diligence → close → asset management. The expensive, error-prone bottleneck is
**underwrite-and-verify**: reconciling T-12s, operating statements, and rent rolls is *"manual,
time-consuming, error-prone… hours to months."* Every broker formats differently, the seller's
pro-forma is optimistic by construction, and the numbers frequently do not tie. This is where
Cyrenza proved it works — and where every serious player converges.

The industry names the real blocker plainly: *"AI adoption rises but trust still lags"* and *"AI
is rewiring underwriting — but can real estate trust it?"* The constraint is not capability; it is
**output you can lend or buy against.**

---

## Part II — The competitive landscape (AI-for-CRE)

The category is busy. Players sort by **which buyer they serve** — proof that "CRE" is not one
market.

**The broad "platform for all of CRE" — Cadastral (now Legora) [deal facts verified].** Cadastral
is "an AI agent platform purpose-built for CRE," marketing **300+ workflows** and an "AI analyst in
a box" across segments. Raised **$9.5M** (Navitas; **JLL Spark, AvalonBay, Equity Residential**),
and in **June 2026 was acquired by Legora ($5.6B legal-AI)**. *(A "50 firms / 40%-per-month"
traction claim was refuted — do not rely on it.)* The broad horizontal position now has a
well-funded, CRE-backed owner.

**The lender / credit wedge — the most crowded room [from companies' own sources]:**
- **Aloan** — vertical lender-side underwriting (rent-roll analysis, NOI normalization, DSCR
  stress-testing, appraisal review, sponsor spreading) alongside the bank's LOS. US community/
  regional banks, credit unions, CDFIs. **Explicit verification/source-traceability** — cross-
  checks rent roll vs appraisal, cites every figure to source page, examiner-auditable.
- **LenderBox** — CRE-lender underwriting, **70+ document types**, "weeks → 35 minutes,"
  **explicit verification/audit-trail** positioning.
- **RealQuant** — newer; **source-citation/provenance** for every extracted value.
- **Blooma** — CRE-lending insights/analytics over the lender's stack; **$15M Series A (Canapi,
  2021)**; notably does *not* claim the verification/reconstruction position.

**The acquisition / modeling side — also crowded:**
- **Primer (PropRise)** — AI document intelligence for acquisition teams; ingests OMs/rent
  rolls/T-12s, maps into existing Excel models.
- **Built AI** — ML extraction from brochures/rent rolls → cash-flow models + business plans;
  acquisition + asset management.
- **Clik.ai** — underwriting/servicing/data-ops for institutions.
- **Archer** — automates underwriting, deal analysis, pipeline; multifamily; investors/brokers/
  lenders/PMs.
- **IntellCRE** — AI underwriting + auto-generated rent/sales comps + investor-facing OMs/BOVs.
- **RedIQ/Radix** — multifamily underwriting with **AI concession-detection** (catching pro-forma
  rent overstatements — close to one of Cyrenza's catches), 10+ yrs deal data.
- **Cactus, Prophia** — additional AI-for-CRE teams (data/analysis).

**The investor / asset-manager wedge — Leni** — agentic multi-agent analysis (underwriting, market
research, memos) for investors/PE/asset managers; positions on **verification / anti-hallucination**.

**The honest read.** "Verification over messy CRE data" is the *explicit* line of at least three
lender-side players and is implied by half the acquisition-side field. **Cyrenza cannot
differentiate by claiming verification, by extracting documents, or by "underwriting faster" —
those are table stakes now.** The VC framing (Sapphire Ventures): *"Models win demos. Wedges win
markets."* What is *not* crowded: genuine reconstruction depth, the compounding firm-memory moat,
and the geographies the entire field ignores.

---

## Part III — The data & software stack (four layers, the rails)

CoStar/ARGUS/Yardi are not new rivals; they are the stack Cyrenza reads from and plugs into.

**Layer 1 — Market data & listings.** **CoStar** leads a **~$33.8B** data market; the CREXi
antitrust case (9th Cir., June 2025; **SCOTUS declined review, Mar 2026 → trial proceeds**) lets
stand allegations of **~90% US listing/info share, ~95% auctions** (a secondary source says ~80%
of internet-based listing/info). Moat = exclusive broker contracts + technological barriers +
two-sided network effects. **Gaps:** no lease comps or non-disclosure-state sales (core valuation
inputs); **strong US/Canada/UK/France, expanding Germany/Spain/Australia — but absent in genuinely
emerging markets.** **CoStar is also betting big on AI across its business** — the incumbent is
arming itself. Alternatives: **CompStak** (crowdsourced **verified lease/sale comps — 4M+ comps,
1.7M properties**; the model for "build the comp set CoStar gates"), **Cherre** (data integration),
**Reonomy/Altus**.

**Layer 2 — Underwriting & valuation modeling.** **ARGUS Enterprise (Altus)** — long *"the
industry standard for property valuation and cash-flow forecasting,"* lease-by-lease + DCF; as of
2026 folded into the cloud **ARGUS Intelligence** (modernizing into a cloud/AI platform).
**Rockport VAL** — modern cloud DCF/valuation challenger. **Excel** still rules the mid-market. Key:
**ARGUS models whatever you type; it does not verify inputs.** Cyrenza sits *upstream*.

**Layer 3 — Operations & accounting.** **Yardi (Voyager)** + **MRI** — enterprise CRE PM/accounting
where rent rolls/leases/T-12s **originate** for managed assets. **RealPage** — multifamily ops +
revenue management; its pricing algorithm drew a **DOJ settlement (proposed Nov 2025)** — a signal
**regulators are now policing CRE-data/algorithm concentration** (a tailwind for a transparency/
verification posture). The deal-relevant insight: **in a transaction, the buyer never gets the
seller's Yardi login — only a PDF/Excel export that loses structure and trust.**

**Layer 4 — Deal & leasing management.** **Dealpath** — enterprise deal management, **$10T+
transacted**, now shipping **"AI Extract" for OMs** (the closest-shaped incumbent is bolting on
AI). **VTS** — leasing/AM pipeline leader, not built for acquisitions. **Northspyre/Altrio** —
niche. These **track and now extract; they do not reconstruct or reconcile.**

**The cross-cutting position.** A deal's numbers start clean in Yardi, get **exported to a PDF
(losing structure + trust)**, and reach the buyer/lender who **cannot see the source system.**
That gap — verifying a messy export no one can see behind — is the **transaction-verification
layer**, and no incumbent owns it: CoStar has *market* data, Yardi has the *seller's* truth, ARGUS
*models* without checking, Dealpath *tracks/extracts* without reconciling. That structural position
is far more defensible than "we verify" as a slogan.

---

## Part IV — The market: size, money, and demand

Why this is worth winning, and why globally:

- **Demand is real and stated.** Per Deloitte, **>50% of CRE firms plan to invest in AI-based
  underwriting within two years**; early adopters report up to **30% cost savings** and faster
  cycles.
- **Capital is flooding in.** PropTech funding hit **$16.7B in 2025 (+68% YoY)**; **January 2026
  alone ~$1.7B (+176% YoY)**; AI-centered proptech grew ~**42%/yr** (vs ~24% non-AI).
- **The market is large and growing** (figures are directional and vary by source): global
  PropTech ~**$40–47B (2025)** heading to **$100–200B+** by the mid-2030s; "AI in real estate"
  put as high as **$303B (2025) → ~$989B (2029)**; AI-in-proptech ~**$160B by 2033**.
- **The willingness-to-pay gradient is the whole reason to go global.** Developed markets
  (US/UK/Europe/Australia) pay a large premium over emerging markets for the same software — the
  basis of "**prove cheaply where it's hard, monetize where it pays.**"

The takeaway: the prize is global and the money is in developed markets, but the category there is
crowded and CoStar-armed. So the *path* matters as much as the destination.

---

## Part V — The global strategy (two tracks)

**South Africa is domino #1, not the endgame.** Why start there: uncontested (no CoStar, no
CRE-underwriting-AI incumbent), the **messiest data** (load-shedding opex, municipal rates/
recoveries, no comp database — so verification matters *most*), and capital-efficient to win. And
a thesis that travels: **if verification holds on SA's chaos, it holds anywhere.** SA is the
hardest proving ground, which makes everywhere else easier — and it produces real reference
customers and a data moat before a single dollar of expensive US competition is engaged.

### Track A — Emerging markets (CoStar-absent): repeat the wedge

SA → rest of Africa → **MEA** → **LatAm**. These markets share SA's profile: **no CoStar, fragmented
data, real CRE activity, rising proptech adoption** (UAE >$30B urban development, Saudi Vision
2030/NEOM; Brazil/Mexico adopting; **"Commercial & Industrial is the fastest-growing, most
lucrative segment in MEA"**). Seed money goes far in emerging proptech. In each, Cyrenza becomes
the **verified-data + verification layer that doesn't otherwise exist** — a CompStak-style verified
comp set built from the firms' own deals, plus the deal-desk on top. In aggregate this is a large,
defensible global business in the long tail the US incumbents will never prioritize.

### Track B — Developed markets (CoStar + crowd present): enter on depth, not position

Here Cyrenza cannot win on "no incumbent" or "we verify." It enters on three things the field
does not own:
1. **Reconstruction depth** — rebuild-and-catch (the tax trap) vs extract-and-cite. Aim the proof
   at the industry's stated blocker (trust), not at speed.
2. **The compounding firm-memory moat** — *no competitor sells "the tool gets smarter about **your
   firm** every deal."* It is the one moat a fresh rival cannot copy and the one that converts a
   tool into an institution.
3. **The underserved mid-market** — too small for ARGUS/CoStar economics, ignored by the
   institutional/lender-focused crowd, still drowning in Excel. A large, winnable beachhead inside
   developed markets.

### The global flywheel

Every market's deals build that market's **verified comp set**. Across Track A and the mid-market
of Track B, Cyrenza accumulates verified CRE data in exactly the places CoStar doesn't serve —
becoming, in aggregate, the **trust-and-data layer for the four-fifths of the world's CRE CoStar
was never built for**, plus the depth layer everywhere. That is the global endgame: not "beat
CoStar in Manhattan," but "own the verified-deal-data and verification layer the incumbents
structurally cannot."

---

## Part VI — What Cyrenza becomes

### As a business
- **What we are:** the verification-and-intelligence layer for CRE deals — the **deal desk** — not
  a data vendor, ops system, or broad platform.
- **Who pays:** the **acquirer/borrower** (easiest first door) and the **lender's credit team**
  (the budget). Same engine; earn the lender by first being the tool borrowers use to survive the
  lender's scrutiny.
- **The path:** **SA proves → emerging markets expand (Track A) → developed-market depth-entry
  (Track B)**; "prove where it's hard and cheap, monetize where it pays."
- **The moat — not the pitch:** "we verify" is contested and copyable. The durable moat is the
  **firm's accumulated structured verified deal-data graph + underwriting memory** (compounding,
  un-copyable) and **the verified-data network across the markets incumbents ignore.** Value-based
  per-seat pricing (Harvey/Legora/Hebbia model), with SA discounted off the global premium.
- **The tailwinds:** stated demand (>50% buying AI underwriting), record funding, and **regulators
  policing CRE-data concentration** (RealPage, CoStar) — which favors a transparency/verification
  posture.

### As a platform
- **Verification spine** — rebuild + tie-out (NOI reconstruction; rent-roll ↔ lease ↔ T-12
  reconciliation; catching what documents hide). Depth, not source-linking.
- **Structured deal-data graph** — vault as entities (units, leases, comps, deals), not PDFs →
  cross-document verification + the firm's **own verified comp set** (fills CoStar's gaps; the only
  comp set where CoStar is absent).
- **Firm-knowledge underwriting memory** — cap-rate standards, vacancy haircuts, deals walked-from,
  realized-vs-projected → Cyrenza becomes *this firm's* analyst and compounds with use.
- **Transaction-layer position + integrations** — sit where data moves between parties; **consume**
  CoStar where present, **pull** from Yardi/ARGUS, **run alongside** the LOS (as Aloan does).
  All-AWS/Bedrock per the infrastructure charter.

### As a product
- **The deal desk: one concierge, ~6 deep skills.** Drop a deal in, talk to one thing. Behind it:
  normalize the rent roll, abstract the leases, **rebuild + tie out the NOI** (the wedge skill),
  build the model, write the memo/IC deck, monitor post-close. **Not a broad multi-vertical fleet** (the retired
  eight-vertical idea), **not Cadastral's 300-workflow sprawl** — focused depth on the deal.
- **The differentiator the user feels:** the field returns *"the data we extracted, with sources."*
  Cyrenza returns *"here's the real number, here's where the seller's version is wrong, here's what
  it does to your value, and here's how it compares to your last three deals."* Extraction →
  reconstruction → judgment.
- **The impact:** the analyst moves from **data-janitor** (days re-keying) to **judgment** (hours);
  verification catches what a tired human misses; the firm's intelligence **compounds** instead of
  walking out with each hire. The pitch is not "faster memos" — it is *"your firm's underwriting
  intelligence stops evaporating."*

---

## What this paper does **not** change

No pivot. Same company, same CRE focus, same verification engine, same firm-knowledge and vault
foundations — pointed at **one shape (the deal desk)** and **one destination (the global market,
reached on two tracks).** The research did not say reposition; it said: don't fight a crowded
field for a shared slogan — win on **depth, the compounding moat, and ground the incumbents
ignore**, and treat SA as the first domino toward a global business, not the business itself.

---

## Open questions for the founder
1. **"Basis"** — which company? Two searches couldn't confirm a CRE "Basis" (collides with an
   accounting-AI firm; possibly you mean **Prophia** or a specific niche player). Name it and it
   gets a profile.
2. **Track-A sequencing** — after SA, is it Africa-first (proximity, similar profile) or a leap to
   MEA (UAE/Saudi capital + C&I growth)?
3. **Track-B first beachhead** — US mid-market multifamily (where RedIQ/Archer already sit) vs UK
   (CoStar present but the verification-depth gap is the same)?

---

## Sources

**Verified (3-0):** Legora–Cadastral acquisition / Cadastral profile / $9.5M raise — legora.com
newsroom; prnewswire.com.

**Competitor profiles (own primary sources; independent verification incomplete):** aloan.ai;
lenderbox.ai; blooma.ai (+ businesswire Series A); leni.co; realquant.ai; proprise.ai (Primer);
builtai.co; clik.ai; archer.re; intellcre.com; adventuresincre.com / apers.app (AI-tools surveys).

**CoStar / antitrust / data / global:** 9th Cir. opinion (law.justia.com, 23-55662, 2025-06-23);
SCOTUS-declines (therealdeal.com, 2026-03); CoStar coverage gaps (compstak.com); CoStar global
expansion + AI (costar.com; costargroup.com press; en.wikipedia.org/wiki/CoStar_Group; tikr.com);
CompStak (compstak.com; cherre.com); Rockport VAL (therockportgroup.com).

**Data & software stack:** ARGUS/Altus (altusgroup.com); Yardi/MRI/RealPage (doorloop.com;
realopssolutions.com; yardi.com); RealPage DOJ settlement (propublica.org; wsgr.com;
multifamilydive.com); Dealpath/VTS (dealpath.com; motioncre.com).

**Market size / funding / demand:** PropTech $16.7B 2025 funding (commercialobserver.com;
multifamilydive.com); market-size ranges (fortunebusinessinsights.com; precedenceresearch.com;
statista.com; blott.com); Deloitte AI-underwriting adoption (via proplab.app / industry surveys);
emerging markets (oxfordbusinessgroup.com; grandviewresearch.com MEA; marketdataforecast.com
Africa).

*Compiled by Claude (Opus 4.8) for Cyrenza, 2026-06-27. Treat competitor self-descriptions and
directional market-size figures as inputs to validate, not settled fact.*
