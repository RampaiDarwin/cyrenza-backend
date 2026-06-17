# The CRE Landscape & the AI-Partner Thesis — a founder's field guide

> Prepared 2026-06-16 for the two founders of Cyrenza. Purpose: make two
> non-CRE-experts genuinely fluent in how Commercial Real Estate works
> (US/global AND South Africa), why, and where AI-as-a-partner creates
> value — the foundation for product, sales, and the investor narrative.
>
> Sourcing: a deep-research fan-out (verified claims tagged ✅; the
> automated synthesis step was interrupted by a usage limit, so the
> US/global synthesis below is assembled by hand from the verified claims
> + a dedicated SA research pass + named-firm data gathered this session).
> Confidence is flagged. The frame throughout: **"software is cheap;
> service is where the value lives."**

---

## 0. The one-paragraph thesis (read this first)

CRE is a **$3.5 trillion-of-US-GDP, 20.4-million-job industry** ([NAIOP 2026 ✅](https://www.naiop.org/news/naiop-news/2026/economic-impacts-of-cre-report/)) that runs on **manual analytical labour** — analysts and valuers hand-building rent rolls, lease abstracts, underwriting models, credit memos, and IC memos in Excel and Word, deal by deal. The software that supports them (CoStar, ARGUS) is a **fraction** of what's actually spent: Sequoia's services-as-software thesis puts the **ratio of services spend to software spend at ~6:1** ([Sequoia ✅](https://sequoiacap.com/article/services-the-new-software/)). The prize is not selling a tool (copilot, per-seat); it is **doing the work** (autopilot, priced on output). In a domain where a wrong number moves millions, the work can only be sold if it is **verifiable** — every figure traceable to its source. That verification layer is Cyrenza's wedge, and it is exactly what Harvey built for legal. The play: **wedge on the cited-extraction spine (lease abstract → rent roll → underwriting → credit/IC memo → valuation support), prove it where it's cheap to reach (South Africa), monetize it where willingness-to-pay is 5× higher (US/global).**

---

## 1. The CRE industry map — how the money actually moves

CRE is not one business; it's a stack of specialist businesses around a single asset. The canonical anchor is **CBRE — the world's largest CRE services firm, $35.8bn total / $20.9bn net revenue in 2024** ([CBRE 10-K ✅](https://ir.cbre.com/financial-reports/sec-filings/content/0001193125-25-072893/d900531dars.pdf)). Reading CBRE's own revenue lines is the fastest way to see the whole industry, because CBRE does almost all of it:

| Segment / line | CBRE 2024 net rev | What the work is | Revenue model |
|---|---|---|---|
| Facilities management | $6,907M (19.3%) | Running occupiers' building portfolios | Recurring outsourcing fee |
| Project / development mgmt | $3,433M + $388M | Fit-outs, construction oversight | Fee % of project |
| **Advisory leasing** | $3,932M (11.0%) | Matching tenants ↔ space (tenant rep + landlord rep) | **Commission on lease value** |
| Property management | $2,123M (5.9%) | Day-to-day operation of owners' buildings | % of collections |
| **Capital markets — sales** | $1,774M (5.0%) | **Investment-sales brokerage** (selling buildings) | **Commission on sale price** |
| **Mortgage origination** | $596M (1.7%) | **Placing CRE debt** (broker between borrower & lender) | Origination fee |
| **Valuation** | $751M (2.1%) | Independent appraisal of value | Fee per instruction |
| Loan servicing | $331M (0.9%) | Administering loans post-close | Recurring servicing fee |
| Investment management | $650M | Running real-estate funds for LPs | Mgmt fee + carry |

Two structural truths leap out: (1) the industry is splitting into **"resilient" recurring revenue** (FM, PM, servicing, recurring fees, valuation) **vs "transactional" deal revenue** (sales, leasing, origination, carry) — and CBRE is deliberately shifting toward the resilient kind ([CBRE ✅](https://ir.cbre.com/financial-reports/sec-filings/content/0001193125-25-072893/d900531dars.pdf)). (2) The **deal/capital lines you're wedging into** — leasing, investment sales, debt origination, valuation — are **fee-on-transaction**: the broker eats only when the deal closes, so anything that lets a team **do more deals with the same headcount is worth real money to them.**

**The named players (the oligopoly).** The top brokerage tier is concentrated: **CBRE (~$191bn investment sales), Newmark ($70.4bn), Colliers ($69.5bn), Cushman & Wakefield ($59.8bn), JLL** ([CommercialSearch — LIKELY, verification cut off](https://www.commercialsearch.com/news/top-commercial-real-estate-brokerage-firms/)). Around them: the **investors** (REITs, private-equity real estate funds, open/closed-end funds, family offices, sovereign/pension LPs); the **lenders** (money-center & regional banks, debt funds, life-cos, agencies/GSEs for multifamily, and the **CMBS** securitization market — a ~$1.8tn US pillar); the **service layer** (appraisers/valuers, environmental & title, CRE lawyers, property & asset managers, developers). Every deal pulls in 5–10 of these counterparties.

**Why this matters for you:** CBRE alone nets ~$21bn — overwhelmingly **labour**, not software. Multiply across the oligopoly + the buy-side + the lenders and the **services/labour pool dwarfs the ~$50bn global CRE-software market.** That gap *is* the services-as-software opportunity.

---

## 2. The people & the deal lifecycle (what the work actually is)

**The career ladder** (buy-side and brokerage mirror investment banking): **Analyst → Associate → VP → Director/Principal → MD/Partner.** Plus the specialists: **broker, underwriter, credit officer, asset manager, appraiser/valuer**, and the **Investment Committee (IC)** that approves capital. On the deal: analysts and associates build the models and memos; VPs/MDs run relationships and sign off; the IC and the lender's **credit committee** are the gates.

**The deal lifecycle and its work products** (this is the map of what Cyrenza produces). The PE/investment process is a defined sequence ([Street of Walls — LIKELY](https://www.streetofwalls.com/finance-training-courses/private-equity-training/private-equity-investment-process/)):

| Stage | The analytical work product | Who builds it | Where the toil is |
|---|---|---|---|
| Sourcing / screening | Quick-look / deal-screen memo | Analyst | Reading teasers/OMs fast, sanity-checking stated NOI |
| Underwriting | **Underwriting model** (cash flow, returns) | Analyst/Associate | Re-keying rent rolls + financials into Excel |
| Diligence | **Lease abstracts, rent-roll normalization**, T-12 review | Analyst (often offshored) | **4–8 hrs per lease, ~10% error rate** (manual) |
| Valuation | **Independent appraisal** (income-cap / DCF / comps) | External appraiser/valuer | On-site inspection + manual comp-pull |
| Debt | **Credit memo** (DSCR, LTV, covenants) | Bank credit analyst | Re-deriving the borrower's numbers from scratch |
| IC approval | **IC / Preliminary Investment Memo** (30–40 pp) | Associate/VP | Assembling everything into a cited narrative |
| Asset mgmt | Asset / business plan, reforecasts | Asset manager | Re-pulling actuals vs underwriting |

**The IC memo / Preliminary Investment Memorandum is typically 30–40 pages** covering executive summary, market, financials, risks, valuation, exit, recommendation ([Street of Walls — LIKELY](https://www.streetofwalls.com/finance-training-courses/private-equity-training/private-equity-investment-process/)) — i.e. exactly the cited, multi-section deliverable Cyrenza's synthesis engine produces.

**What they're measured on / why they behave as they do:** brokers on **closed transaction volume** (commission); buy-side on **IRR / deals-done**; lenders on **a clean credit book** (and avoiding the loss that ends a career); appraisers on **defensible, standard-compliant value** (their signature carries liability). The common thread: **everyone is accountable for a number, and a wrong number is catastrophic** — which is why "fast but unverifiable" AI is useless to them and "cited and checkable" AI is adoptable.

---

## 3. Where the work is broken, slow, and expensive

- **Diligence is manual and offshored.** Lease abstraction runs **~4–8 hours and ~$90–250 per lease** by paralegals, or ~$50–100 offshore (1–5 days) — and AI tools already undercut this to ~$15/lease ([Lextract](https://lextract.io/)). A single deal can have dozens to hundreds of leases.
- **Re-keying is everywhere.** Rent rolls and financials arrive as PDFs/Excel and get hand-re-entered into the underwriting model — the single most repeated, error-prone task on the desk.
- **The bottleneck is analyst-hours, not capital.** A team can only underwrite as many deals as its analysts can model. That cap on throughput is the real constraint AI relieves.
- **The cost of a wrong number is the whole deal** — an overstated NOI or missed lease clause misprices an asset by millions. This is why trust/verification is not a feature, it's the product.

---

## 4. The incumbent tools — and the gaps AI fills

| Tool | What it is | ~Cost | What it does NOT do |
|---|---|---|---|
| **CoStar** | The comps/lease/market **data** spine (US/UK/EU/AU) | avg ACV **$15,130**, $3k–$23k ([Vendr](https://www.vendr.com/buyer-guides/costar)); median ~$40k enterprise | Doesn't *do the analytical work* — it's data, not a deal-team member; **no Africa coverage** |
| **ARGUS (Altus)** | The CRE **cash-flow/valuation modelling** standard | per-seat SaaS, now a platform | Doesn't read your documents or draft your memo; you still build the inputs by hand |
| Dealpath | Deal/pipeline management | enterprise | Workflow tracking, not analysis |
| MRI / Yardi | Property-management **systems of record** | enterprise | Operations/accounting, not deal analysis |
| Cherre / Bloomberg / Capital IQ | Data aggregation / capital-markets data | enterprise | Data feeds, not work product |
| **Excel + Word** | Where the underwriting model, rent roll, and memo are actually *built* | — | Everything manual; no extraction, no citation, no verification |

**The gap is the same everywhere:** incumbents sell **data and modelling shells**; nobody **does the work end-to-end with a verifiable output.** That is the open lane.

---

## 5. The AI-partner thesis (the heart of it)

**The numbers behind your quote.** Sequoia's services-as-software essay: the **services-to-software spend ratio is ~6:1** ([✅](https://sequoiacap.com/article/services-the-new-software/)). The business-model shift is from **selling tools (copilot, per-seat) to selling the work itself (autopilot)** — and the *work budget dwarfs the tool budget*. The recommended GTM is to **wedge via the outsourced, intelligence-heavy task and expand into the larger insourced pool** ([✅](https://sequoiacap.com/article/services-the-new-software/)). That is, verbatim, Cyrenza's wedge-then-expand plan.

**Where AI genuinely partners with (not replaces) the CRE professional:**
- **Extraction & abstraction** — lease abstracts, rent-roll normalization, OM/financial parsing. Pure toil; highest-confidence automation; immediate ROI vs the $90–250 manual cost.
- **Underwriting support** — building the cash-flow model from extracted inputs; running base/downside/upside.
- **Drafting cited memos** — credit memos, IC memos, valuation-support narratives, every number footnoted to its source.
- **Valuation support** — income-cap + DCF + comps assembled for a registered valuer/credit team to review and sign (decision support, not a signed opinion).
- **Deal screening** — triage a teaser into a go/no-go in minutes.

**The measurable value** is the loaded cost of the **hours replaced** plus the **deals-per-analyst** lift — and adoption proof exists next door: Harvey self-reports **20+ hours saved per user per month** ([Harvey — LIKELY](https://www.harvey.ai/)). Frame the sale on *output*, not seats.

**Why verification/citation is non-negotiable in CRE.** The professional is personally accountable for the number. An AI memo is only usable if every figure is **traceable and checkable** — which is precisely Cyrenza's six-marker provenance + deterministic resolution gates. In a trust domain, **"cited and checkable" beats "fast and confident" every time.** This is the moat a thin GPT-wrapper cannot copy.

---

## 6. The Harvey-for-CRE playbook

**How Harvey won legal:** wedge on the high-toil, high-stakes drafting/research task; demand-grade **trust** (lawyers cannot use an un-checkable answer); land the top of the market (**60+ of the AmLaw 100** — [Harvey, LIKELY](https://www.harvey.ai/)); expand from one task to "your AI deal/legal team"; price per-seat into firms whose people bill enormous hourly rates. Result this session's data confirms: **$300M ARR, $11B valuation, ~1,500 customers in ~3.5 years.**

**The analogous CRE path:** the **wedge** is the cited-extraction spine (lease abstract → rent roll → underwriting → credit/IC memo → valuation support); the **trust requirement** is identical (verifiable citations in a high-stakes domain); the **expansion** runs across the industry map (deal desk → asset management → portfolio → the whole CBRE-shaped surface). 

**The legal-vs-CRE differences that change the playbook:** (1) CRE's data is **messier and less centralized** than case law — there's no Westlaw-grade corpus; whoever builds the structured-data layer **owns a moat legal AI never had**. (2) CRE work is **numbers-first** (models, valuations), so the verification problem is quantitative, not just textual. (3) Buyers are **more fragmented** (brokers, REITs, funds, banks) than the AmLaw concentration — so the wedge persona matters more.

**Who else is going for it (the field, from this session's data):** **EliseAI ($2.2B)** — multifamily ops/leasing comms; **Basis ($1.15B)** — agentic CRE accounting; **Juniper Square ($1.1B)** — investment management; **CoStar** building its own AI on its data moat. **What's still open:** the **deal-desk analytical + verification layer** — the cited underwriting/credit/IC/valuation work product — has **no breakout owner.** That is the slot.

---

## 7. The numbers (the prize)

| Metric | Figure | Source / confidence |
|---|---|---|
| US CRE contribution to GDP (2025) | **$3.5 trillion**, 20.4M jobs, $1.3T earnings | [NAIOP ✅](https://www.naiop.org/news/naiop-news/2026/economic-impacts-of-cre-report/) |
| US CRE ongoing-operations GDP (2025) | $2.0T, 13.1M jobs, 73.8bn sq ft stock | [NAIOP ✅ (2-0)](https://www.naiop.org/news/naiop-news/2026/economic-impacts-of-cre-report/) |
| US CRE debt originated (2024) | **$498bn** (+16%; 2022 peak $816bn) | [MBA ✅](https://www.mba.org/news-and-research/newsroom/news/2025/04/24/total-commercial-real-estate-borrowing-and-lending-increased-16-percent-in-2024) |
| Largest services firm (CBRE) net rev | $20.9bn (mostly labour) | [CBRE ✅](https://ir.cbre.com/financial-reports/sec-filings/content/0001193125-25-072893/d900531dars.pdf) |
| **Services : software spend ratio** | **~6 : 1** | [Sequoia ✅](https://sequoiacap.com/article/services-the-new-software/) |
| Global CRE-software market | ~$26bn (2024) → ~$50bn (2032) | (session) Verified Market Research |
| CRE-AI unicorns (2025) | EliseAI $2.2B, Basis $1.15B, Juniper Square $1.1B | (session) |
| CoStar (the data incumbent) | ~$13–17bn mkt cap, $3.2bn rev | (session) |
| Proptech VC (2025) | $16.7bn (+68% YoY); AI-native $4.5bn | (session) |

**The headline:** the CRE *software* market is ~$50bn, but the **services/labour pool that AI can capture is multiples larger** (the 6:1 ratio; CBRE's $21bn of labour alone hints at the scale). Price on the **work**, and the addressable number is the service spend, not the licence spend.

---

## 8. South Africa — the proving ground (condensed; full cited brief on file)

SA is a **superb design partner and proving ground, but a marginal primary-revenue market** — and that conclusion is forced by one number.

- **Willingness-to-pay is ~5× compressed.** The SA analyst/valuer you displace earns **~$27–28k**, not ~$150k ([Macdonald & Co salary survey ✅](https://report.macdonaldandcompany.com/report/2024-2025/south-africa-real-estate-salaries/)). Your "replace the service" ceiling is 5× lower than the identical US pitch. **Price SA as a proving ground; monetize the same engine globally.**
- **There is no CoStar in SA** (Africa isn't on its roadmap). Data is fragmented across the Deeds Office, Rode, Lightstone (residential-strong), SAPOA (office-only), MSCI (institutional-only), and broker Excel. Harder product — but **whoever builds the SA data layer owns it.**
- **Anchor SA TAM on MSCI's ~R400bn of professionally-managed property**, not the >R350bn listed-cap (Vukile ~65% Iberia, Growthpoint ~24% Australia — the listed sector is partly offshore).
- **A US model misprices every SA deal** without: **gross/semi-gross leases** (landlord absorbs opex, not triple-net); **fixed ~8%/yr escalations** (not CPI — year-5 ≈ +36%); **load-shedding diesel** opex (Growthpoint R47m/6mo); **~9–11% cap rates** as baseline (not distress, ~400–600bps above US prime); the **REIT s25BB regime** (75% income test + 60% gearing cap + a *separate* JSE 75%-distribution rule).
- **MDA/MRI is the system of record at ~70% of SA's listed REITs** — your integration target.
- **The valuation + rent-roll + lease-abstract triplet is the highest-value document set** — SA lends on LTV struck off a **mandatory independent SACPVP/IVS valuation** built from the rent roll + leases. LTV, lending, and trust all converge there. That *is* the wedge.
- **Supply constraint = adoption argument:** only **~1,500 senior valuers** in the entire country (2,452 registered).
- **Demand is real and funded:** Growthpoint already automates (1,100+ municipal invoices/mo via RPA partner 1ai); **REdimension Capital closed a ~$14m proptech fund** (Hyprop, Growthpoint, Burstone, RMB). The **deal-desk analytical AI layer has no SA incumbent.**

*(SA returns context: SA Listed Property +29% in 2024; Cape Town office vacancy 6.5% vs Joburg 16.7% end-2024 — [Moneyweb, LIKELY](https://www.moneyweb.co.za/news/south-africa/sas-reits-how-they-did-in-2024-and-the-outlook-now/).)*

---

## 9. US vs SA — the contrast that runs the strategy

| Dimension | United States / global | South Africa |
|---|---|---|
| Market scale | $3.5T GDP, $498bn debt/yr | ~R400bn institutional stock |
| Willingness-to-pay | High (analyst ≈ $150k) | **~5× lower** (analyst ≈ $28k) |
| Data substrate | CoStar + ARGUS (rich, paid) | **No CoStar** — fragmented, build-your-own |
| Lender market | Fragmented; banks + debt funds + **CMBS** | Concentrated **bank club** + REIT treasuries; **no CMBS** |
| Leases | Triple-net common | **Gross/semi-gross**; fixed ~8% escalations |
| Valuation regime | State-by-state, USPAP, MAI | **National SACPVP, IVS-aligned, mandatory** |
| Regulator surface | **50+ state commissions** | **2 national bodies** (cleaner to target) |
| Cap rates | ~4–7% prime | ~9–11% baseline |
| AI incumbents (deal desk) | Several point tools; slot still open | **None — greenfield** |

**The strategy this contrast dictates:** **build & prove in SA** (cheap to reach, IVS-standardised, MDA-centric, a flagship REIT already buys automation, 2 national rulebooks not 50) → **monetize in the US/global** (5× WTP, richer data substrate to ride, the $3.5T work pool). The thing that makes SA hard to monetize (no CoStar, fragmented data) is the thing that, **once solved, becomes the defensible data moat.**

---

## 10. The Cyrenza conclusion

1. **Sell the work, not the seat.** The 6:1 services-to-software ratio is the whole reason this is a big company. Price on output (per deliverable / per deal / per-seat for the team that runs it), anchored to the loaded cost of the hours replaced — not on a software licence.
2. **The wedge is the cited-extraction spine** — lease abstract → rent roll → underwriting → credit/IC memo → valuation support — because that's the highest-toil, highest-stakes, most-verifiable work, and it converges with the mandatory-valuation trust gate (especially in SA).
3. **Verification is the moat.** In a domain where a wrong number ends careers, "cited and checkable" is the only adoptable form of AI. Cyrenza's provenance + resolution gates are the product, not a feature.
4. **Geography: SA proves, global pays.** Don't price SA like the US; do use it to build the product the US will pay 5× for.
5. **The slot is open.** EliseAI/Basis/Juniper Square own ops/accounting/admin; the **deal-desk analytical + verification layer has no owner.** That is the Harvey-of-CRE seat — and it's empty.

---

## Sources (US/global verified set)
- [CBRE 2024 10-K / Annual Report ✅](https://ir.cbre.com/financial-reports/sec-filings/content/0001193125-25-072893/d900531dars.pdf) · [CBRE Q4/FY2024 results ✅](https://ir.cbre.com/press-releases/detail/246/cbre-group-inc-reports-financial-results-for-q4-and-full)
- [MBA — 2024 CRE/multifamily originations $498bn ✅](https://www.mba.org/news-and-research/newsroom/news/2025/04/24/total-commercial-real-estate-borrowing-and-lending-increased-16-percent-in-2024)
- [NAIOP — Economic Impacts of CRE 2026 ($3.5T GDP) ✅](https://www.naiop.org/news/naiop-news/2026/economic-impacts-of-cre-report/) · [NAIOP 2024 ($2.5T GDP) ✅](https://www.naiop.org/contributions24)
- [Sequoia — Services: The New Software (6:1) ✅](https://sequoiacap.com/article/services-the-new-software/)
- [CommercialSearch — top brokerages (LIKELY)](https://www.commercialsearch.com/news/top-commercial-real-estate-brokerage-firms/)
- [Street of Walls — PE investment process / PIM (LIKELY)](https://www.streetofwalls.com/finance-training-courses/private-equity-training/private-equity-investment-process/)
- [Vendr — CoStar ACV](https://www.vendr.com/buyer-guides/costar) · [Harvey AI (LIKELY)](https://www.harvey.ai/) · [Lextract](https://lextract.io/)
- SA sources: see the dedicated SA brief (SACPVP, JSE, SARS IN97, SARB, MSCI/Absa, SAPOA, Macdonald & Co, Nedbank CIB, Growthpoint/1ai, REdimension).

> **Thin-data flags (do NOT present as fact without a footnote):** SA bank commercial-property-debt total; SA DSCR/ICR covenant conventions; SA commercial fee %s; **SA CRE-software TAM / willingness-to-pay (undocumented — bottom-up build only)**; the ~50,000 SA practitioner count (Auditor-General misstatement caveat); the brokerage-volume and Harvey-adoption figures tagged LIKELY (verification was cut off).
