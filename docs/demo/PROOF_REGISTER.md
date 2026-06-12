# Proof Register — baked deliverables (auto-inspected)

| artifact_type | agent | format | footnotes | source files cited | words | date |
|---|---|---|---|---|---|---|
| lease_abstract | lease-review | docx | 89 | 2 | 4216 | 2026-06-11 |
| cre_debt_placement | cre-debt-placement | docx | 130 | 3 | 5666 | 2026-06-11 |
| development_feasibility_memo | cre-development-feasibility | docx | 137 | 3 | 9237 | 2026-06-11 |
| asset_business_plan | cre-asset-intelligence | docx | 105 | 3 | 5768 | 2026-06-11 |
| credit_memo | cre-credit-memo | docx | 88 | 4 | 5808 | 2026-06-12 |

Checks per artifact: structural footnotes present, zero fabricated source refs, zero chat narration. Rent-roll workbook proven separately (6 structured sheets, 3/3 tenants grounded).

The credit_memo bake (2026-06-12) is additionally server-side gate-verified: fabricated citations now flip `review_status` to `failed` via the post-synthesis resolution gates — `[PROV:...]` chunks against Weaviate AND `[FIRM:...]` artifact ids against the tenant's artifacts table (`validate_firm_markers`, added after a bake on a zero-artifact tenant rendered an invented "Firm prior work: art-nedbank-history" footnote). The registered exemplar is the gate-clean artifact from a turn in which the agent's first attempt was gate-failed and voluntarily re-done — the fail-visible loop working end to end. Bake harness: `scripts/bake_credit_memo_grounded.py`.