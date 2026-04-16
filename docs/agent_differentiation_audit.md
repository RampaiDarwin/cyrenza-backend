# Agent Differentiation Audit

Pairwise cosine similarity within each vertical over a blob of ``system_prompt + routing_profile + mission + objectives.description``. High-overlap threshold: **0.90**.

**Total pairs audited:** 360
**HIGH_OVERLAP pairs:** 0
**REVIEW pairs:** 97

## business (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| operations-analysis | process-improvement | 0.8627 | REVIEW |
| business-intelligence | operations-analysis | 0.8231 | REVIEW |
| business-intelligence | business-research | 0.8067 | REVIEW |
| change-planning | operations-analysis | 0.7897 | REVIEW |
| client-support | operations-analysis | 0.7807 | REVIEW |
| procurement-research | vendor-risk | 0.7791 | REVIEW |
| business-research | operations-analysis | 0.7670 | REVIEW |
| business-research | procurement-research | 0.7637 | REVIEW |
| business-intelligence | client-support | 0.7596 | REVIEW |

## commercial_real_estate (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| cre-asset-intelligence | cre-portfolio-management | 0.8436 | REVIEW |
| cre-portfolio-management | cre-underwriting | 0.8418 | REVIEW |
| cre-acquisition-pipeline | cre-underwriting | 0.8352 | REVIEW |
| cre-capital-markets | cre-underwriting | 0.8306 | REVIEW |
| cre-capital-markets | cre-portfolio-management | 0.8284 | REVIEW |
| cre-acquisition-pipeline | cre-capital-markets | 0.8211 | REVIEW |
| cre-investment-memo | cre-underwriting | 0.8124 | REVIEW |
| cre-acquisition-pipeline | cre-portfolio-management | 0.8069 | REVIEW |
| cre-acquisition-pipeline | cre-asset-intelligence | 0.8018 | REVIEW |
| cre-asset-intelligence | cre-underwriting | 0.7999 | REVIEW |
| cre-capital-markets | cre-investment-memo | 0.7933 | REVIEW |
| cre-portfolio-management | cre-valuation | 0.7866 | REVIEW |
| cre-underwriting | cre-valuation | 0.7822 | REVIEW |
| cre-asset-intelligence | cre-valuation | 0.7795 | REVIEW |
| cre-acquisition-pipeline | cre-investment-memo | 0.7750 | REVIEW |
| cre-asset-intelligence | cre-capital-markets | 0.7695 | REVIEW |
| cre-investment-memo | cre-portfolio-management | 0.7690 | REVIEW |

## consulting (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| competitor-intelligence | industry-intelligence | 0.8793 | REVIEW |
| advisory-research | industry-intelligence | 0.8406 | REVIEW |
| advisory-research | strategy-development | 0.8373 | REVIEW |
| advisory-research | competitor-intelligence | 0.8121 | REVIEW |
| industry-intelligence | strategy-development | 0.8089 | REVIEW |
| advisory-research | market-research-ops | 0.8068 | REVIEW |
| competitor-intelligence | strategy-development | 0.7946 | REVIEW |
| industry-intelligence | market-research-ops | 0.7865 | REVIEW |
| benchmark-analysis | industry-intelligence | 0.7827 | REVIEW |
| organizational-planning | strategy-development | 0.7782 | REVIEW |
| benchmark-analysis | competitor-intelligence | 0.7774 | REVIEW |

## finance (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| audit-support | financial-reporting | 0.8343 | REVIEW |
| financial-reporting | fpa-research | 0.8287 | REVIEW |
| cost-analysis | fpa-research | 0.8263 | REVIEW |
| deal-diligence | valuation-analysis | 0.8225 | REVIEW |
| deal-diligence | financial-reporting | 0.8059 | REVIEW |
| forecast-modeling | fpa-research | 0.7907 | REVIEW |
| financial-reporting | valuation-analysis | 0.7854 | REVIEW |
| financial-reporting | portfolio-intelligence | 0.7829 | REVIEW |
| financial-reporting | treasury-research | 0.7803 | REVIEW |
| fpa-research | treasury-research | 0.7646 | REVIEW |
| cost-analysis | deal-diligence | 0.7636 | REVIEW |
| audit-support | fpa-research | 0.7631 | REVIEW |
| cost-analysis | financial-reporting | 0.7622 | REVIEW |
| audit-support | deal-diligence | 0.7620 | REVIEW |
| fpa-research | valuation-analysis | 0.7606 | REVIEW |
| cost-analysis | valuation-analysis | 0.7546 | REVIEW |
| cost-analysis | treasury-research | 0.7540 | REVIEW |
| fpa-research | portfolio-intelligence | 0.7512 | REVIEW |

## insurance (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| claims-analytics | claims-review | 0.8584 | REVIEW |
| coverage-advisory | policy-review | 0.8179 | REVIEW |
| policy-review | underwriting-research | 0.8066 | REVIEW |
| coverage-advisory | underwriting-research | 0.7928 | REVIEW |
| policy-renewal | policy-review | 0.7677 | REVIEW |
| actuarial-modeling | underwriting-research | 0.7648 | REVIEW |
| actuarial-modeling | claims-analytics | 0.7646 | REVIEW |
| insurance-risk | underwriting-research | 0.7642 | REVIEW |
| claims-review | policy-review | 0.7626 | REVIEW |
| insurance-risk | reinsurance-research | 0.7536 | REVIEW |

## legal (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| compliance-advisory | regulatory-research | 0.8885 | REVIEW |
| discovery-research | litigation-support | 0.8834 | REVIEW |
| contract-review | contract-tracking | 0.8277 | REVIEW |
| compliance-advisory | governance-risk | 0.8266 | REVIEW |
| legal-document | legal-knowledge | 0.8170 | REVIEW |
| case-law-research | legal-knowledge | 0.8058 | REVIEW |
| case-law-research | legal-document | 0.7976 | REVIEW |
| discovery-research | legal-document | 0.7908 | REVIEW |
| contract-review | legal-document | 0.7893 | REVIEW |
| case-law-research | litigation-support | 0.7775 | REVIEW |
| governance-risk | regulatory-research | 0.7685 | REVIEW |
| compliance-advisory | contract-review | 0.7684 | REVIEW |
| legal-document | litigation-support | 0.7675 | REVIEW |
| governance-risk | legal-document | 0.7603 | REVIEW |
| compliance-advisory | litigation-support | 0.7503 | REVIEW |
| compliance-advisory | contract-tracking | 0.7502 | REVIEW |

## marketing (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| brand-strategy | positioning-analysis | 0.8090 | REVIEW |
| campaign-planning | performance-insights | 0.7982 | REVIEW |
| campaign-planning | media-spend | 0.7915 | REVIEW |
| customer-journey | performance-insights | 0.7884 | REVIEW |
| campaign-planning | content-analysis | 0.7647 | REVIEW |
| growth-intelligence | performance-insights | 0.7625 | REVIEW |
| content-analysis | performance-insights | 0.7542 | REVIEW |

## residential_real_estate (10 agents, 45 pairs)

| agent_a | agent_b | cosine | tier |
|---|---|---|---|
| deal-evaluation | transaction-research | 0.8645 | REVIEW |
| property-research | property-valuation | 0.7943 | REVIEW |
| buyer-intelligence | client-advisory | 0.7803 | REVIEW |
| housing-market | property-valuation | 0.7798 | REVIEW |
| client-advisory | transaction-research | 0.7738 | REVIEW |
| buyer-intelligence | deal-evaluation | 0.7732 | REVIEW |
| housing-market | property-research | 0.7623 | REVIEW |
| client-advisory | listing-optimization | 0.7611 | REVIEW |
| deal-evaluation | housing-market | 0.7587 | REVIEW |

