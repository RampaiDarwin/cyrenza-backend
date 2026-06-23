#!/usr/bin/env python3
"""
curate_produces.py — apply hand-curated produces lists to every
active industry agent YAML.

This supersedes the heuristic output of inject_produces.py for the
160 active agents as of v1.1. Each entry below is the result of
reading the agent's name, description, archetype, and the artifacts
available in its vertical's catalog, and picking the artifact_types
that specialist actually produces.

Re-run after a real change to an agent's role or after a new
artifact_type ships:

    python scripts/website/curate_produces.py            # dry-run
    python scripts/website/curate_produces.py --write    # apply

The CI gate at tests/test_agent_produces_resolves.py ensures every
artifact_id referenced below resolves to a real template_spec.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[2]
AGENT_ROOT = REPO / "cyrenza" / "agents" / "definitions"
TEMPLATE_SPECS = REPO / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"

VERTICALS = (
    "legal", "finance", "insurance",
    "commercial_real_estate", "residential_real_estate",
    "consulting", "marketing", "business",
)


# =====================================================================
# CURATED MAPPING — 160 active industry agents
# =====================================================================
# Each entry: agent_id -> ordered list of artifact_type values the
# specialist actually produces. Order matters — the most-canonical
# deliverable for that agent goes first.
#
# Curation principles:
#   - If a deliverable is "owned" by another more specialised agent,
#     don't list it on this one (e.g. only finance-credit-memo lists
#     credit_memo as its primary deliverable).
#   - Generic types (analysis, memo, plan, brief, report, proposal,
#     rfp_response) are NOT included unless they're the canonical
#     output (e.g. client-proposal does ship `proposal`).
#   - Each list is 1-6 entries. Many specialists produce one or two
#     artifacts; that's correct, not a gap.
# =====================================================================

CURATED: dict[str, list[str]] = {
    # ---------------- LEGAL (28) ----------------
    "case-law-research": [
        "case_law_research_brief", "legal_research_memo", "case_memo",
    ],
    "compliance-advisory": [
        "compliance_memo", "regulatory_compliance_memo",
        "privacy_compliance_program_memo", "regulatory_filing_memo",
    ],
    "contract-review": [
        "contract_review", "nda_review_memo", "msa_review_memo",
        "license_agreement_review", "employment_agreement_review",
    ],
    "contract-tracking": [
        "contract_review", "msa_review_memo", "license_agreement_review",
    ],
    "discovery-research": [
        "discovery_plan", "deposition_outline",
        "witness_examination_outline", "case_memo",
    ],
    "governance-risk": [
        "governance_memo", "board_resolution",
        "regulatory_compliance_memo",
    ],
    "legal-bankruptcy-counsel": [
        "restructuring_plan_memo", "motion",
    ],
    "legal-board-pack": [
        "board_pack", "board_resolution", "governance_memo",
    ],
    "legal-cap-table-maintenance": [
        "cap_table_memo", "convertible_securities_memo", "s1_section",
    ],
    "legal-class-action": [
        "class_certification_memo", "litigation_strategy_memo", "motion",
    ],
    "legal-document": [
        "contract_review", "due_diligence", "msa_review_memo",
        "license_agreement_review", "employment_agreement_review",
    ],
    "legal-employment-law": [
        "employment_agreement_review", "employment_counseling_memo",
        "ethics_hotline_report",
    ],
    "legal-energy-environmental": [
        "energy_environmental_memo", "regulatory_compliance_memo",
        "regulatory_filing_memo",
    ],
    "legal-government-contracts": [
        "government_contracts_memo", "regulatory_compliance_memo",
        "regulatory_filing_memo", "disclosure_schedule_item",
    ],
    "legal-hsr-filing": [
        "hsr_analysis", "regulatory_filing_memo",
        "regulatory_compliance_memo",
    ],
    "legal-international-counsel": [
        "cross_border_ma_memo", "regulatory_compliance_memo",
        "due_diligence",
    ],
    "legal-investigation-timeline": [
        "investigation_timeline", "white_collar_investigation_memo",
        "litigation_strategy_memo",
    ],
    "legal-knowledge": [
        "legal_research_memo", "regulatory_compliance_memo",
        "conflict_check_memo",
    ],
    "legal-ma-due-diligence": [
        "due_diligence", "contract_review", "disclosure_schedule_item",
        "hsr_analysis",
    ],
    "legal-patent-prosecution-support": [
        "patent_memo",
    ],
    "legal-privacy-counsel": [
        "privacy_compliance_program_memo", "dpia", "privacy_policy",
        "privacy_policy_audit", "regulatory_compliance_memo",
    ],
    "legal-real-estate-counsel": [
        "lease_abstract", "due_diligence", "opinion_letter",
    ],
    "legal-securities-counsel": [
        "periodic_securities_report_memo", "s1_section",
        "regulatory_compliance_memo", "regulatory_filing_memo",
        "disclosure_schedule_item",
    ],
    "legal-tax-counsel": [
        "tax_planning_memo", "cross_border_ma_memo",
        "regulatory_compliance_memo",
    ],
    "legal-trial-prep": [
        "trial_prep_memo", "witness_examination_outline", "motion",
    ],
    "legal-white-collar": [
        "white_collar_investigation_memo", "investigation_timeline",
        "litigation_strategy_memo",
    ],
    "litigation-support": [
        "motion", "deposition_outline", "discovery_plan",
        "mediation_brief", "settlement_memo",
    ],
    "regulatory-research": [
        "regulatory_compliance_memo", "regulatory_filing_memo",
        "legal_research_memo",
    ],

    # ---------------- FINANCE (30) ----------------
    "audit-support": [
        "audit_memo", "audit_walkthrough_memo",
    ],
    "cost-analysis": [
        "cost_breakdown_analysis",
    ],
    "credit-risk": [
        "credit_analysis", "credit_memo", "private_credit_memo",
        "portfolio_review_memo",
    ],
    "deal-diligence": [
        "quality_of_earnings_memo", "pe_deal_execution_memo",
        "transaction_summary_memo",
    ],
    "finance-audit-support-specialist": [
        "audit_walkthrough_memo", "audit_memo", "premium_audit_memo",
    ],
    "finance-convertibles": [
        "convertible_securities_memo",
    ],
    "finance-credit-memo": [
        "credit_memo", "credit_analysis", "private_credit_memo",
    ],
    "finance-equity-research": [
        "equity_research", "dcf_valuation_memo",
        "quarterly_earnings_analysis",
    ],
    "finance-fairness-opinion": [
        "fairness_opinion", "dcf_valuation_memo", "valuation",
        "esop_valuation_memo",
    ],
    "finance-fixed-income-research": [
        "fixed_income_research_report", "credit_analysis",
    ],
    "finance-fund-formation": [
        "fund_formation_memo", "fund_strategy_memo",
        "hedge_fund_lp_letter",
    ],
    "finance-fx-rates": [
        "fx_rates_advisory_memo", "treasury_review",
    ],
    "finance-hedge-fund-lp-comms": [
        "hedge_fund_lp_letter", "lp_letter", "pcap_statement",
    ],
    "finance-impairment-testing": [
        "impairment_testing_memo", "dcf_valuation_memo",
    ],
    "finance-lbo-model-narrative": [
        "lbo_analysis", "forecast_model_narrative",
    ],
    "finance-lp-letter": [
        "lp_letter", "pcap_statement", "capital_call_memo",
    ],
    "finance-pe-deal-execution": [
        "pe_deal_execution_memo", "lbo_analysis", "capital_markets_memo",
    ],
    "finance-pitchbook-production": [
        "pitch_book", "sell_side_advisory_memo", "management_presentation",
        "teaser_document", "ib_selling_memorandum",
    ],
    "finance-private-credit": [
        "private_credit_memo", "credit_memo", "credit_analysis",
    ],
    "finance-quant-strategy": [
        "quant_strategy_memo", "equity_research",
    ],
    "finance-restructuring": [
        "restructuring_advisory_memo", "recapitalization_memo",
    ],
    "finance-s1-section-drafting": [
        "s1_section", "ipo_readiness_memo", "capital_markets_memo",
    ],
    "finance-sell-side-advisory": [
        "sell_side_advisory_memo", "ib_selling_memorandum",
        "confidential_information_memorandum", "fairness_opinion",
    ],
    "finance-spac-advisory": [
        "spac_advisory_memo",
    ],
    "financial-reporting": [
        "flash_report", "periodic_securities_report_memo", "fpa_plan",
        "quarterly_earnings_analysis",
    ],
    "forecast-modeling": [
        "forecast_model_narrative", "fpa_plan",
        "carve_out_operating_plan",
    ],
    "fpa-research": [
        "fpa_plan", "flash_report", "forecast_model_narrative",
    ],
    "portfolio-intelligence": [
        "portfolio_review_memo", "asset_management_report",
    ],
    "treasury-research": [
        "treasury_review", "fx_rates_advisory_memo",
    ],
    "valuation-analysis": [
        "valuation", "dcf_valuation_memo", "sotp_valuation_memo",
        "lbo_analysis", "precedent_transactions_memo",
        "trading_comps_analysis",
    ],

    # ---------------- INSURANCE (26) ----------------
    "actuarial-modeling": [
        "actuarial_report", "solvency_capital_memo",
    ],
    "claims-analytics": [
        "claims_report", "claims_reserve_analysis",
        "fraud_investigation_report", "claims_adjustment_narrative",
    ],
    "claims-review": [
        "claims_adjustment_narrative", "claims_report",
        "coverage_gap_analysis", "bad_faith_defense_memo",
    ],
    "coverage-advisory": [
        "coverage_gap_analysis", "coverage_opinion_memo",
        "policy_wording_analysis",
    ],
    "fraud-insights": [
        "fraud_investigation_report",
    ],
    "insurance-agriculture": [
        "agriculture_insurance_memo", "broker_submission_package",
    ],
    "insurance-cat-model-commentary": [
        "cat_model_commentary", "exposure_analysis_memo",
        "ils_cat_bond_memo",
    ],
    "insurance-claims-reserve-analysis": [
        "claims_reserve_analysis", "loss_run_analysis",
    ],
    "insurance-commercial-fleet": [
        "commercial_fleet_memo",
    ],
    "insurance-cyber": [
        "cyber_insurance_memo", "incident_response_plan",
    ],
    "insurance-directors-officers": [
        "directors_officers_memo", "d_and_o_application_package",
    ],
    "insurance-energy": [
        "energy_insurance_memo",
    ],
    "insurance-environmental": [
        "environmental_insurance_memo",
    ],
    "insurance-group-health-tpa": [
        "group_health_tpa_memo",
    ],
    "insurance-ils-cat-bond": [
        "ils_cat_bond_memo", "cat_model_commentary",
        "reinsurance_treaty_memo",
    ],
    "insurance-life-settlement": [
        "life_settlement_memo",
    ],
    "insurance-marine": [
        "marine_insurance_memo",
    ],
    "insurance-producer-commission-ops": [
        "producer_commission_ops_memo", "broker_opinion_of_value",
        "broker_submission_package",
    ],
    "insurance-professional-liability": [
        "professional_liability_memo",
    ],
    "insurance-reinsurance-treaty-review": [
        "reinsurance_treaty_memo", "retrocession_placement_memo",
    ],
    "insurance-risk": [
        "solvency_capital_memo", "exposure_analysis_memo",
    ],
    "insurance-workers-comp": [
        "workers_comp_memo",
    ],
    "policy-renewal": [
        "policy_wording_analysis", "broker_submission_package",
    ],
    "policy-review": [
        "policy_wording_analysis", "coverage_gap_analysis",
    ],
    "reinsurance-research": [
        "reinsurance_treaty_memo", "retrocession_placement_memo",
        "ils_cat_bond_memo",
    ],
    "underwriting-research": [
        "broker_submission_package", "exposure_analysis_memo",
        "policy_wording_analysis",
    ],

    # ---------------- COMMERCIAL REAL ESTATE (17) ----------------
    "cre-acquisition-pipeline": [
        "acquisition_pipeline_summary", "cre_investment_memo",
        "broker_proposal", "property_tour_memo",
    ],
    "cre-asset-intelligence": [
        "asset_management_report", "asset_business_plan",
        "property_management_report",
    ],
    "cre-capital-markets": [
        "cre_debt_placement",
    ],
    "cre-construction-draw-analysis": [
        "construction_draw_analysis",
    ],
    "cre-debt-placement": [
        "cre_debt_placement", "rfp_response",
    ],
    "cre-development-feasibility": [
        "development_feasibility_memo", "condo_conversion_analysis",
        "zoning_and_entitlements_memo",
    ],
    "cre-investment-memo": [
        "cre_investment_memo", "underwriting_memo",
    ],
    "cre-net-lease": [
        "net_lease_memo", "tenant_credit_review",
    ],
    "cre-portfolio-management": [
        "asset_management_report", "asset_business_plan",
    ],
    "cre-receivership": [
        "cre_workout_memo", "disposition_memo",
    ],
    "cre-tax-abatement": [
        "cre_tax_abatement",
    ],
    "cre-tenant-research": [
        "tenant_credit_review",
    ],
    "cre-underwriting": [
        "underwriting_memo", "argus_cash_flow_summary",
        "rent_roll_analysis",
    ],
    "cre-valuation": [
        "cre_valuation", "broker_proposal",
    ],
    "cre-waterfall-promote": [
        "cre_waterfall_promote",
    ],
    "cre-zoning-compliance": [
        "zoning_and_entitlements_memo", "entitlement_risk_memo",
    ],
    "lease-review": [
        "cam_reconciliation_narrative", "estoppel_certificate_review",
        "rent_roll_analysis",
    ],

    # ---------------- RESIDENTIAL REAL ESTATE (14) ----------------
    "residential-buyer-intelligence": [
        "buyer_counseling_memo", "buyer_presentation",
        "offer_strategy_memo",
    ],
    "residential-client-advisory": [
        "buyer_counseling_memo", "relocation_referral_package",
    ],
    "residential-deal-evaluation": [
        "offer_strategy_memo", "cma",
    ],
    "residential-housing-market": [
        "farm_area_market_report", "market_study_memo",
    ],
    "residential-listing-optimization": [
        "listing_presentation", "listing_agent_brief", "open_house_plan",
    ],
    "residential-mortgage-research": [
        "mortgage_pre_approval_review", "mortgage_scenario_analysis",
        "refinance_analysis_memo",
    ],
    "residential-property-research": [
        "cma", "hoa_review_memo", "residential_inspection_review",
    ],
    "residential-property-valuation": [
        "cma", "residential_appraisal_narrative",
    ],
    "residential-rental-yield": [
        "rental_yield_report",
    ],
    "residential-appraisal-narrative": [
        "residential_appraisal_narrative",
    ],
    "residential-foreclosure-reo": [
        "foreclosure_reo_memo", "loan_modification_memo",
    ],
    "residential-inspection-review": [
        "residential_inspection_review",
    ],
    "residential-title-commitment-review": [
        "residential_title_commitment_review",
    ],
    "residential-transaction-research": [
        "closing_checklist", "closing_timeline_memo",
        "seller_disclosure_statement",
    ],

    # ---------------- CONSULTING (17) ----------------
    "advisory-research": [
        "expert_network_synthesis", "market_study_memo",
    ],
    "benchmark-analysis": [
        "benchmark_study", "gap_analysis", "capability_gap_assessment",
    ],
    "client-proposal": [
        "client_proposal", "proposal", "rfp_response",
    ],
    "competitor-intelligence": [
        "competitive_battlecard", "positioning_doc",
    ],
    "consulting-case-team-brief": [
        "case_team_brief", "executive_summary_deck", "mbb_slide",
    ],
    "consulting-expert-network-synthesis": [
        "expert_network_synthesis",
    ],
    "consulting-mbb-slide-builder": [
        "mbb_slide", "executive_summary_deck",
    ],
    "consulting-org-redesign": [
        "org_redesign_memo", "org_design_document",
    ],
    "consulting-pe-value-creation": [
        "pe_value_creation_memo", "hundred_day_plan",
        "value_capture_plan",
    ],
    "consulting-pricing-strategy": [
        "consulting_pricing_strategy_memo", "pricing_strategy_memo",
    ],
    "consulting-supply-chain": [
        "supply_chain_strategy_memo",
    ],
    "industry-intelligence": [
        "industry_study", "market_study_memo",
    ],
    "market-research-ops": [
        "market_study_memo",
    ],
    "organizational-planning": [
        "org_design_document", "org_redesign_memo",
    ],
    "stakeholder-research": [
        "stakeholder_map", "change_story_narrative",
    ],
    "strategy-development": [
        "strategic_recommendation", "growth_strategy_memo",
        "gtm_strategy_memo",
    ],
    "transformation-research": [
        "transformation_roadmap", "operating_model_design",
        "target_state_design",
    ],

    # ---------------- MARKETING (14) ----------------
    "brand-strategy": [
        "brand_strategy_document", "brand_audit", "brand_guidelines_doc",
    ],
    "campaign-planning": [
        "campaign_plan", "launch_plan",
    ],
    "content-analysis": [
        "content_strategy", "content_calendar", "brand_audit",
    ],
    "customer-journey": [
        "customer_journey_map",
    ],
    "growth-intelligence": [
        "growth_model", "growth_strategy_memo",
    ],
    "marketing-brand-audit": [
        "brand_audit", "brand_guidelines_doc",
    ],
    "marketing-creative-brief": [
        "creative_brief", "brief",
    ],
    "marketing-crisis-comms": [
        "crisis_communications_plan", "press_release",
    ],
    "marketing-pr-plan": [
        "pr_plan", "media_plan", "press_release",
    ],
    "media-spend": [
        "media_plan", "performance_report_marketing",
    ],
    "performance-insights": [
        "performance_report_marketing", "web_analytics_report",
    ],
    "positioning-analysis": [
        "positioning_doc", "messaging_architecture",
    ],
    "segmentation-research": [
        "customer_segmentation_study", "segmentation_study",
    ],
    "trend-intelligence": [
        "industry_study", "market_study_memo",
    ],

    # ---------------- BUSINESS OPERATIONS (14) ----------------
    "business-change-management": [
        "change_management_orchestration_memo", "change_management_plan",
        "change_story_narrative",
    ],
    "business-intelligence": [
        "kpi_scorecard_memo", "performance_report",
        "quarterly_business_review",
    ],
    "business-policy-draft": [
        "policy_draft", "hr_policy", "vendor_management_policy",
        "data_retention_policy",
    ],
    "business-program-portfolio": [
        "program_portfolio_memo", "project_charter",
        "steering_committee_update",
    ],
    "business-research": [
        "business_case_memo", "market_study_memo",
    ],
    "business-sox-narrative": [
        "sox_narrative", "process_documentation",
    ],
    "change-planning": [
        "change_plan",
    ],
    "client-support": [
        "client_proposal", "business_case_memo",
    ],
    "compliance-intelligence": [
        "compliance_memo", "regulatory_compliance_memo",
    ],
    "hr-talent-management": [
        "talent_review", "compensation_review_memo", "hr_policy",
        "performance_review_document",
    ],
    "operations-analysis": [
        "operational_review", "current_state_assessment",
    ],
    "process-improvement": [
        "process_documentation", "standard_operating_procedure",
    ],
    "procurement-research": [
        "procurement_analysis", "rfp_document",
    ],
    "vendor-risk": [
        "vendor_risk_assessment", "vendor_management_policy",
    ],
}


def loadable_yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=2, offset=0)
    return y


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="apply curated produces lists (default: dry-run)")
    args = ap.parse_args()

    valid = {p.stem for p in TEMPLATE_SPECS.glob("*.yaml")}

    # Validate the curated dict before touching any YAML.
    bad: list[str] = []
    for aid, lst in CURATED.items():
        for entry in lst:
            if entry not in valid:
                bad.append(f"  {aid} → {entry}")
    if bad:
        print("FATAL: curated entries reference unknown template_specs:",
              file=sys.stderr)
        for b in bad:
            print(b, file=sys.stderr)
        return 2

    yaml_rt = loadable_yaml()
    summary = {"updated": 0, "unchanged": 0, "missing_curation": [],
               "ghost_agents": []}

    for v in VERTICALS:
        for f in sorted((AGENT_ROOT / v).glob("*.yaml")):
            data = yaml_rt.load(f.read_text())
            if not isinstance(data, dict):
                continue
            if data.get("status") and data.get("status") != "active":
                continue
            aid = data.get("agent_id", f.stem)

            if aid not in CURATED:
                summary["missing_curation"].append(f"{v}/{aid}")
                continue

            curated_list = CURATED[aid]
            existing = list(data.get("produces", []) or [])

            if existing == curated_list:
                summary["unchanged"] += 1
                continue

            data["produces"] = curated_list
            if args.write:
                with f.open("w") as fh:
                    yaml_rt.dump(data, fh)
                summary["updated"] += 1
            else:
                print(f"  [dry] {v:<25} {aid:<45} "
                      f"=> {', '.join(curated_list)}")
                summary["updated"] += 1

    # Reverse check: agents in CURATED that don't exist in the repo.
    seen = set()
    for v in VERTICALS:
        for f in (AGENT_ROOT / v).glob("*.yaml"):
            try:
                d = yaml_rt.load(f.read_text())
                if isinstance(d, dict) and d.get("status") == "active":
                    seen.add(d.get("agent_id", ""))
            except Exception:
                pass
    summary["ghost_agents"] = sorted(set(CURATED.keys()) - seen)

    print()
    print(f"updated:           {summary['updated']}")
    print(f"unchanged:         {summary['unchanged']}")
    print(f"missing curation:  {len(summary['missing_curation'])} "
          f"{'(' + ', '.join(summary['missing_curation'][:5]) + '…)' if summary['missing_curation'] else ''}")
    print(f"ghost agents:      {len(summary['ghost_agents'])} "
          f"{'(' + ', '.join(summary['ghost_agents'][:5]) + ')' if summary['ghost_agents'] else ''}")

    if not args.write:
        print("\n(dry-run — pass --write to apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
