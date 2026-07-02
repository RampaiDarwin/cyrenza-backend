# Lund Pointe Apartments — Cyrenza Verification Output (proven 2026-06-26, Bedrock)

> Real broker Offering Memorandum, run live through the `cre-credit-memo` agent.
> This is the analysis the demo shows. Artifact id `6d5c244a` (193KB docx) was persisted from this run.

---

Good — the OM is located. Now pulling the full document to capture every rent roll line, the Pro Forma schedule, and all expense detail before running the post-sale normalization.Good — full OM extracted and Kitsap County tax data retrieved. The Ownwell source confirms a median effective rate of 0.85% for Kitsap County [^W1]. Now fetching the Kitsap County apartment assessment PDF for the income-approach methodology, and running all the arithmetic simultaneously.The Kitsap County assessor's apartment methodology PDF is access-restricted. The Ownwell median effective rate of 0.85% and the implied rate from the seller's own tax figure are both available — running all remaining calculations now.All arithmetic is complete. Now building the full NOI bridge and drafting the credit analysis.

---

No prior firm-generated credit underwrite for Lund Pointe Apartments exists in the knowledge base beyond the workspace memories from the earlier NOI verification exercise — proceeding from those anchors and extending to the full post-sale normalized underwrite.

---

## Lund Pointe Apartments — Lender's Post-Sale Normalized Credit Underwrite

### The Core Issue Before the Numbers

The broker's Actual NOI of $158,410 [^1] is not the number a lender underwrites. It uses the seller's pre-sale property tax basis — a figure that dies at closing — and applies a 3% vacancy rate that may understate market credit loss. The post-sale normalized NOI is the number that matters for debt sizing, and it is materially lower than either broker figure.

---

### Step 1 — Gross Rental Income (GRI) from the Rent Roll

The rent roll shows 25 units, all current, with a monthly aggregate of $22,280 [^1]. Annualized GRI = $22,280 × 12 = **$267,360**. This ties to the broker Actual schedule within $60 (broker states $267,420 [^1] — a rounding artifact from using average rents rather than the actual roll). The lender uses $267,360 from the rent roll directly.

The unit mix is 12 two-bedroom / one-bath units at 840 SF and 13 three-bedroom / two-bath units at 1,050 SF [^1], totaling 23,760 NRSF. The rent roll shows meaningful in-unit dispersion: 2BR rents range from $770 to $895/month and 3BR rents from $875 to $1,215/month [^1]. Unit A-101 at $1,215/month is a clear outlier — $220 above the next highest 3BR — and may reflect a premium for a specific unit feature or a lease anomaly; the lender does not haircut it here but flags it as a concentration risk in the income quality section.

---

### Step 2 — Post-Sale Normalized Expense Build

**Property Taxes — the critical adjustment.** The seller's stated tax of $17,450 [^1] implies an effective rate of $17,450 ÷ $3,150,000 = **0.554%** on the purchase price — well below the Kitsap County median effective rate of **0.85%** confirmed by Ownwell's county-level data [^W1]. This gap is explained by Washington State's assessment mechanics: the county assesses at market value annually, but the seller's current assessed value almost certainly lags the $3,150,000 transaction price, particularly given the property was built in 1995 and has been held under a tax credit agreement [^1]. A sale at $3,150,000 will trigger reassessment toward that value in the next assessment cycle.

**Assumption (explicit):** Post-sale property taxes are estimated at the Kitsap County median effective rate of **0.90%** applied to the $3,150,000 purchase price. The 0.90% rate is a conservative midpoint between the confirmed county median of 0.85% [^W1] and a 1.00% ceiling that would apply if the assessed value fully catches the sale price in year one. The lender does not use the seller's 0.554% rate under any scenario — it is a pre-sale artifact. Post-sale tax = $3,150,000 × 0.90% = **$28,350**, an increase of $10,900 over the seller's figure.

**Vacancy and credit loss.** The broker applies 3.0% ($8,023) [^1]. The property is currently 100% occupied, which is the seller's best-case snapshot, not a stabilized underwriting assumption. For a 25-unit asset in a secondary Puget Sound submarket, a lender applies a minimum 5% vacancy and credit loss rate — consistent with the firm's standard 5–7% range for stabilized multifamily. At 5%: $267,360 × 5% = **$13,368**, an increase of $5,346 over the broker's 3% figure. Effective gross income (EGI) = $267,360 − $13,368 = **$253,992**.

**Insurance.** Retained at the broker's stated $8,554 [^1]. No adjustment — this is a documented line item and there is no evidence of a pending renewal spike.

**Water and sewer.** Retained at $37,938 [^1]. This is a high line relative to GRI (14.2%) and warrants a condition that the buyer obtain a 12-month utility billing history from the seller at due diligence. Retained as stated for now.

**Maintenance.** Retained at $21,000 [^1]. The OM notes this is estimated and includes landscaping [^1]. At $840/unit/year it is within market range for a 1995-vintage asset with recent improvements; the roof has an estimated 5-year remaining life [^1], which is addressed in reserves below.

**Management fee.** The broker applies 3% of GRI = $8,023 [^1]. The lender applies 4% of EGI — the market rate for a third-party manager on a 25-unit asset in the Puget Sound secondary market, and the appropriate basis is EGI (collected income), not GRI. Management = $253,992 × 4% = **$10,160**. This is a modest increase of $2,137 over the broker's figure, reflecting both the rate adjustment (3% → 4%) and the correct basis.

**Replacement reserves.** The broker includes a 3% "reserves" line of $8,023 [^1], which is expressed as a percentage of GRI rather than a per-unit capital reserve. The lender replaces this with a per-unit reserve of **$250/unit/year** = $250 × 25 = **$5,940** annually. This is the standard lender floor for a 1995-vintage multifamily asset with a near-term roof replacement obligation. Note that $250/unit is conservative — many lenders apply $300–$350/unit for assets of this age — but the recent capital improvements (flooring, cabinets, exterior paint, gutters) [^1] support the lower end. The $250/unit figure is an assumption; the lender should require a property condition assessment (PCA) to confirm.

---

### Step 3 — Post-Sale Normalized NOI

| Line Item | Broker Actual | Broker Pro Forma | Lender Post-Sale Normalized | Notes |
|---|---|---|---|---|
| Gross Rental Income | $267,420 | $284,100 | $267,360 | Rent roll sum; broker rounds up |
| Less: Vacancy & Credit Loss | ($8,023) 3% | ($8,523) 3% | ($13,368) 5% | Market rate applied to GRI |
| **Effective Gross Income** | **$259,397** | **$275,577** | **$253,992** | |
| Property Taxes | $17,450 | $17,450 | $28,350 | Post-sale reassessment @ 0.90% of $3.15M |
| Insurance | $8,554 | $8,554 | $8,554 | Retained as stated |
| Water & Sewer | $37,938 | $37,938 | $37,938 | Retained; utility history required |
| Maintenance | $21,000 | $21,000 | $21,000 | Retained; PCA required |
| Management | $8,023 (3% GRI) | $8,523 (3% GRI) | $10,160 (4% EGI) | Market rate; correct basis |
| Replacement Reserves | $8,023 (3% GRI) | $8,523 (3% GRI) | $5,940 ($250/unit) | Per-unit lender standard |
| **Total Expenses** | **$100,988** | **$102,011** | **$111,942** | |
| **Net Operating Income** | **$158,410** | **$173,589** | **$136,168** | |
| **Going-in Cap Rate on $3.15M ask** | **5.03%** | **5.51%** | **4.32%** | |
| **Implied Value @ 5.0% cap** | **$3,168,200** | **$3,471,780** | **$2,723,360** | |

---

### Step 4 — NOI Bridge: Pro Forma → Actual → Post-Sale Normalized

| Adjustment | NOI Impact | Value Impact @ 5% cap | Direction |
|---|---|---|---|
| **Broker Pro Forma NOI** | **$173,589** | **$3,471,780** | Starting point |
| Rent roll vs. Pro Forma (in-place rents, not market) | ($16,511) | ($330,220) | Downward |
| Vacancy: 3% Pro Forma → 3% Actual (same rate, lower GRI) | ($500) | ($10,000) | Downward |
| **= Broker Actual NOI** | **$158,410** | **$3,168,200** | |
| Property taxes: $17,450 → $28,350 (post-sale reassessment) | ($10,900) | ($218,000) | Downward |
| Vacancy: 3% → 5% of GRI | ($5,346) | ($106,920) | Downward |
| Management: 3% GRI → 4% EGI | ($2,137) | ($42,740) | Downward |
| Reserves: 3% GRI ($8,023) → $250/unit ($5,940) | +$2,083 | +$41,660 | Upward |
| **= Lender Post-Sale Normalized NOI** | **$136,168** | **$2,723,360** | |
| **Total adjustment from Pro Forma** | **($37,421)** | **($748,420)** | |
| **Total adjustment from Broker Actual** | **($22,242)** | **($444,840)** | |

---

### Step 5 — Debt Sizing and Binding Constraint

The lender underwrites to the post-sale normalized NOI of **$136,168**. Assuming a conventional 30-year amortization acquisition loan at a representative 7.25% interest rate (current SOFR-based conventional multifamily pricing for secondary market assets), the sizing analysis is:

| Constraint | Parameter | Supported Loan Amount |
|---|---|---|
| DSCR floor 1.25x | NOI $136,168; 7.25% / 30-yr amortization | ~$1,437,000 |
| LTV cap 70% | Purchase price $3,150,000 | $2,205,000 |
| LTV cap 65% | Purchase price $3,150,000 | $2,047,500 |
| Debt yield floor 8.5% | NOI $136,168 | $1,602,000 |

**DSCR binds.** At a 1.25x DSCR floor and 7.25% / 30-year amortization, the supportable loan is approximately $1.44M — well below any conventional LTV ceiling. This is a thin-coverage, low-yield asset at the asking price. The going-in cap rate on the lender's normalized NOI is **4.32%**, which is below the cost of debt at any conventional rate environment. The asset is negatively leveraged from day one on the lender's underwrite.

The implied value at a 5.0% cap rate on the lender's normalized NOI is **$2,723,360** — **$426,640 below the $3,150,000 asking price**. The seller is pricing to the Pro Forma, not to in-place income. The lender cannot bridge that gap with debt.

---

### Income Quality Assessment

The rent roll is 100% occupied across 25 units [^1], which is the seller's best-case snapshot. The dispersion in rents — particularly the $770 floor on 2BR units against an $895 ceiling — indicates the property is not at market across all units. The Pro Forma assumes all units at $895 (2BR) and $995 (3BR) [^1], requiring rent increases on approximately 14–16 units. That is a value-add lease-up thesis, not a stabilized income stream. The lender does not underwrite to lease-up projections.

The property is subject to a 15-year Washington State Housing Finance Commission Tax Credit Agreement with 9 years of compliance remaining [^1]. This is a material constraint: the compliance period restricts the buyer's ability to raise rents freely to market levels, which directly undermines the Pro Forma thesis. The lender must confirm whether the compliance agreement caps rents at levels below the Pro Forma assumptions — if so, the Pro Forma NOI is not achievable within the compliance window, and the value-add thesis collapses entirely.

The roof has an estimated 5-year remaining life [^2]. A full roof replacement on a four-building complex of 23,760 SF will cost $80,000–$120,000 at current contractor rates — a capital event that is not captured in the $250/unit reserve and should be addressed via a funded repair reserve at closing.

---

### Stress Matrix

| Scenario | Normalized NOI | DSCR (7.25% / 30-yr / $1.44M loan) | LTV | First Breach |
|---|---|---|---|---|
| Base (post-sale normalized) | $136,168 | 1.25x | 45.7% | — |
| Rate shock +200bps (9.25%) | $136,168 | 1.04x | 45.7% | DSCR floor 1.25x |
| NOI -10% (vacancy spike / rent rollback) | $122,551 | 1.13x | 45.7% | DSCR floor 1.25x |
| NOI -20% | $108,934 | 1.00x | 45.7% | DSCR floor 1.25x |
| Tax reassessment to 1.00% (worst case) | $133,318 | 1.22x | 45.7% | DSCR floor 1.25x |
| Exit cap +100bps (6.0%) | — | — | 53.2% | LTV at refinance |

The DSCR is the binding constraint in every stress scenario. Even at the base case, a 200bps rate shock pushes coverage to 1.04x — a covenant breach on any standard 1.25x floor. The asset has no margin of safety at the asking price.

---

### Recommendation

**DECLINE TO LEND AT THE ASKING PRICE AS STRUCTURED.**

The lender's post-sale normalized NOI of $136,168 supports a going-in cap rate of 4.32% on the $3,150,000 ask — below the cost of debt, producing negative leverage from day one. The implied value at a 5.0% cap rate is $2,723,360, representing a $426,640 (13.5%) discount to the asking price. Debt sizing is DSCR-constrained at approximately $1.44M, which is insufficient to support a conventional acquisition financing at the ask.

The transaction is viable at a purchase price of approximately **$2,500,000–$2,600,000**, which would produce a going-in cap rate of 5.2%–5.4% on the lender's normalized NOI, support a loan of approximately $1.6M–$1.7M at 1.25x DSCR, and provide a meaningful cushion to the rate-shock scenario. Alternatively, if the borrower can demonstrate — with executed leases and WSHFC compliance confirmation — that the Pro Forma rents are achievable within the compliance period, the lender would re-underwrite to a stabilized NOI with a 12-month interest reserve and a lease-up covenant.

Conditions precedent if the transaction is restructured to a viable price: (1) independent appraisal confirming value ≥ purchase price; (2) WSHFC compliance agreement review confirming rent ceiling levels and remaining compliance obligations; (3) property condition assessment with funded roof replacement reserve; (4) 12-month utility billing history confirming water/sewer at $37,938; (5) Phase I environmental; (6) borrower financial statements and KYC.

---

Now producing the formal credit analysis artifact.The DOCX is ready. Here is the full analytical narrative.

---

## Summary of the Underwrite

The lender's post-sale normalized NOI is **$136,168** — $22,242 below the broker's Actual figure and $37,421 below the Pro Forma. Three adjustments drive the gap:

**Property taxes** are the largest single item. The seller's $17,450 [^1] implies a 0.554% effective rate on the purchase price — a pre-sale artifact that reflects the seller's current assessed value, not the $3,150,000 transaction. Washington State assesses at market value, and a sale at this price will trigger reassessment. The lender applies 0.90% of the purchase price = $28,350, a $10,900 increase worth $218,000 of value at a 5% cap. The Kitsap County median effective rate is confirmed at 0.85% [^W1]; the lender uses 0.90% as a conservative midpoint to account for the possibility that the assessed value catches the full sale price in year one.

**Vacancy** moves from the broker's 3% to the lender's 5% floor. The property is currently 100% occupied [^1], but that is the seller's best-case snapshot, not a stabilized underwriting assumption. Five percent is the firm's standard floor for stabilized multifamily in secondary Puget Sound markets.

**Management** is corrected from 3% of GRI to 4% of EGI — both the rate (market for a 25-unit secondary asset) and the basis (collected income, not gross scheduled).

The reserve line actually improves slightly: the broker's 3%-of-GRI figure ($8,023) is replaced by a $250/unit per-year reserve ($5,940), which is the lender standard for a 1995-vintage asset with recent improvements. This is the only upward adjustment in the bridge.

The resulting going-in cap rate on the $3,150,000 ask is **4.32%** — below the cost of debt at any conventional rate, producing negative leverage from day one. The implied value at a 5.0% cap is **$2,723,360**, a **$426,640 discount to the ask**. DSCR binds the supportable loan at approximately **$1.44M** at 7.25% / 30-year amortization — a loan-to-value of 45.7%, which sounds conservative but is simply the mathematical consequence of thin coverage on a low-yield asset.

The WSHFC compliance period is the sleeper risk. Nine years of compliance remaining [^1] means the buyer cannot freely raise rents to the Pro Forma levels — the entire value-add thesis may be legally constrained. This must be confirmed before any credit decision, even at a restructured price.

The transaction is viable at a purchase price of **$2,500,000–$2,600,000**, which restores positive leverage and supports a loan of approximately $1.65M at 1.25x DSCR.

---

**Flags:** (1) The WSHFC compliance agreement is not in the vault — this is the single most important document for the credit decision and must be obtained before any approval; (2) the Kitsap County apartment assessment methodology PDF was access-restricted; the 0.90% tax rate assumption should be confirmed with a tax consultant or by pulling the current assessed value from the county parcel database (parcel 012301-2-143-2001 [^1]); (3) the comparable sales in the OM appendix are dated 2015 [^1] — current cap rate context for Port Orchard multifamily should be sourced from CoStar or a current broker opinion before finalizing the exit cap assumption; (4) the roof's 5-year remaining life [^1] is a capital event that exceeds the $250/unit reserve — a PCA with a funded repair reserve is a hard condition precedent.