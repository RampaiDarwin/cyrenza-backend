"""Reviewer agent integration (Tranche 10 10A).

Runs the ``system-reviewer`` agent against every synthesised artifact
between the integrity gate and storage. The reviewer returns a
structured verdict — ``{passed, issues}``. The synthesis layer:

* Ships immediately when ``passed=True``.
* Retries synthesis ONCE when ``passed=False`` and at least one issue
  is severity >= ``major``. The retry prompt carries the reviewer's
  patch instructions.
* Ships with a visible ``review_issues_banner`` payload when the
  retry also fails — better to ship with a flag than not at all.

The module never raises. On reviewer outage / parse failure, the
artifact ships with ``review_status='not_reviewed'`` and the reviewer
metric ticks ``parse_failed=true``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


REVIEWER_AGENT_ID = "system-reviewer"

# D2: industry-specialised reviewers. Reference verticals have
# hand-authored YAMLs under ``agents/definitions/_system/``; every
# other industry falls through to the generic ``system-reviewer``.
INDUSTRY_REVIEWER_AGENT_IDS: dict[str, str] = {
    "legal": "system-reviewer-legal",
    "finance": "system-reviewer-finance",
    "residential_real_estate": "system-reviewer-residential-re",
    "commercial_real_estate": "system-reviewer-commercial-re",
    "insurance": "system-reviewer-insurance",
    "consulting": "system-reviewer-consulting",
    "marketing": "system-reviewer-marketing",
    "business": "system-reviewer-business",
}


# ---------------------------------------------------------------------------
# T-AE Phase 0 P0.7 — Archetype-specialised reviewers.
#
# A vertical reviewer like ``system-reviewer-legal`` is reviewing four
# structurally different deliverables — litigation briefs, M&A contract
# redlines, regulatory memos, patent prosecution. One checklist can't
# carry the depth for all four. The archetype layer is additive: an
# archetype-specialist reviewer is used when present, with graceful
# fall-through to the vertical reviewer and then the generic.
#
# Lookup order (implemented in _pick_reviewer_agent_id):
#   1. ``system-reviewer-{vertical}-{archetype}`` — if loaded.
#   2. ``system-reviewer-{vertical}``              — existing behaviour.
#   3. ``system-reviewer``                         — generic fallback.
#
# Archetype mapping is keyed on artifact_type. Unknown types drop to
# the vertical reviewer (no archetype resolved). Adding a new archetype
# specialist is a YAML add + one row in this table; no code change.
# ---------------------------------------------------------------------------

# artifact_type → archetype slug (lowercase, hyphenated). The archetype
# slug is joined into the agent_id as ``system-reviewer-{vertical}-{slug}``.
ARTIFACT_TYPE_TO_ARCHETYPE: dict[str, dict[str, str]] = {
    # Legal — four sub-practices with distinct review disciplines.
    "legal": {
        # Transactional: contracts, M&A diligence, lease reviews, NDAs,
        # cap tables, corporate governance / board packs.
        "contract_review": "transactional",
        "due_diligence": "transactional",
        "merger_agreement": "transactional",
        "nda_review": "transactional",
        "msa_review": "transactional",
        "spa_review": "transactional",
        "cap_table_memo": "transactional",
        "lease_abstract": "transactional",
        "board_pack": "transactional",
        # Phase 3 Batch 7 — RE legal transactions (PSA + JV + leasing
        # + financing + workouts). Routes to transactional archetype.
        "cre_legal_transaction_memo": "transactional",
        # Cross-border M&A + foreign-investment screening + multi-
        # jurisdictional antitrust. Cross-border deal work is
        # transactional with regulatory overlay; primary fit is
        # transactional (deal structuring + reps + warranties).
        "cross_border_ma_memo": "transactional",
        # Bankruptcy + restructuring counsel — DIP financing, plan
        # confirmation, asset sales. Transactional archetype (deal
        # mechanics + creditor negotiation).
        "restructuring_plan_memo": "transactional",
        # Litigation: briefs, motions, depositions, case memos,
        # internal investigation timelines.
        "case_memo": "litigation",
        "motion": "litigation",
        "motion_in_limine": "litigation",
        "deposition_outline": "litigation",
        "pleading_draft": "litigation",
        "litigation_brief": "litigation",
        "investigation_timeline": "litigation",
        # Phase 3 Batch 7 — class certification + MDL + CAFA +
        # settlement-class. Routes to litigation archetype.
        "class_certification_memo": "litigation",
        # White collar defense + internal investigation + DOJ CEP +
        # FCPA + DPA / NPA. Routes to litigation (investigation
        # discipline + privilege protection + DOJ engagement).
        "white_collar_investigation_memo": "litigation",
        # Regulatory: compliance, privacy, government investigations,
        # HSR / antitrust pre-filings.
        "regulatory_compliance_memo": "regulatory",
        "dpia": "regulatory",
        "sec_filing_memo": "regulatory",
        "antitrust_review": "regulatory",
        "hsr_analysis": "regulatory",
        # Phase 3 Batch 7 — securities-counsel periodic filings (10-K /
        # 10-Q / 8-K + Section 16). Routes to regulatory archetype.
        "periodic_securities_report_memo": "regulatory",
        # Tax planning + structuring + IRS dispute. Tax practice is
        # regulatory-adjacent (Treasury / IRS authority + Circular
        # 230 + position-strength hierarchy).
        "tax_planning_memo": "regulatory",
        # Employment + HR investigation + RIF + WARN + ADA / FMLA.
        # Routes to regulatory archetype (DOL + EEOC + state agency
        # framework).
        "employment_counseling_memo": "regulatory",
        # Privacy compliance + DPIA + GDPR + CCPA + AI Act. Routes to
        # regulatory archetype.
        "privacy_compliance_program_memo": "regulatory",
        # Government contracts — FAR / DFARS / CMMC / bid protest /
        # CDA. Routes to regulatory archetype (federal-acquisition-
        # regulation framework).
        "government_contracts_memo": "regulatory",
        # Energy + environmental + climate disclosure + IRA tax
        # credits. Routes to regulatory archetype (FERC + EPA + state-
        # PUC framework).
        "energy_environmental_memo": "regulatory",
        # IP: patents, trademarks, copyright.
        "patent_memo": "ip",
        "trademark_opinion": "ip",
        "copyright_analysis": "ip",
        # Trial prep + strategy (Phase 3 Batch 6 — gap-closing).
        # Routes to litigation archetype as primary fit.
        "trial_prep_memo": "litigation",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "board_resolution": "transactional",
        "case_law_research_brief": "litigation",
        "compliance_memo": "regulatory",
        "conflict_check_memo": "transactional",
        "convertible_securities_memo": "regulatory",
        "disclosure_schedule_item": "transactional",
        "discovery_plan": "transactional",
        "employment_agreement_review": "regulatory",
        "ethics_hotline_report": "transactional",
        "governance_memo": "transactional",
        "legal_research_memo": "transactional",
        "license_agreement_review": "transactional",
        "litigation_strategy_memo": "litigation",
        "mediation_brief": "transactional",
        "msa_review_memo": "transactional",
        "nda_review_memo": "transactional",
        "opinion_letter": "transactional",
        "privacy_policy": "regulatory",
        "privacy_policy_audit": "regulatory",
        "regulatory_filing_memo": "regulatory",
        "s1_section": "transactional",
        "settlement_memo": "transactional",
        "witness_examination_outline": "transactional",
    },
    # Finance — four sub-practices.
    "finance": {
        # M&A: sell-side and buy-side M&A pitchbooks, fairness opinions.
        "pitch_book": "ma",
        "fairness_opinion": "ma",
        "investment_memo": "ma",
        "valuation": "ma",
        "deal_memo": "ma",
        # Phase 3 Batch 8 — sell-side M&A advisory (auction + LOI + DA +
        # earn-out). PE deal execution (LBO + IC + 100-day plan).
        # Fund formation (LPA + PPM + side letter — fund-formation has
        # M&A + governance discipline overlap; routes to ma archetype).
        "sell_side_advisory_memo": "ma",
        "pe_deal_execution_memo": "ma",
        "fund_formation_memo": "ma",
        # Private credit / LBO / lender-side underwriting.
        "credit_memo": "credit",
        "credit_analysis": "credit",
        "lbo_analysis": "credit",
        "covenant_analysis": "credit",
        "underwriting_memo": "credit",
        # Phase 3 Batch 8 — private credit + direct lending. Restructuring
        # advisory (LME + Chapter 11 + DIP — credit-distressed archetype).
        "private_credit_memo": "credit",
        "restructuring_advisory_memo": "credit",
        # Equity / debt capital markets — issuer-side.
        "s1_section": "ecm-dcm",
        "bond_prospectus_section": "ecm-dcm",
        "ratings_memo": "ecm-dcm",
        # Phase 3 Batch 8 — convertibles + equity-linked + PIPE. SPAC
        # advisory (formation + de-SPAC + going-public alternative).
        "convertible_securities_memo": "ecm-dcm",
        "spac_advisory_memo": "ecm-dcm",
        # Equity research / macro / sector primers + LP communications.
        "equity_research": "research",
        "sector_primer": "research",
        "market_update": "research",
        "fpa_plan": "research",
        "lp_letter": "research",
        # Phase 3 Batch 8 — fixed income + structured products research.
        # Hedge fund LP communications (DDQ + ODD + monthly / quarterly).
        # Quantitative strategy research. FX + rates risk management
        # (research / treasury overlap; routes to research archetype).
        "fixed_income_research_report": "research",
        "hedge_fund_lp_letter": "research",
        "quant_strategy_memo": "research",
        "fx_rates_advisory_memo": "research",
        # Audit + assurance + impairment testing — finance-acct archetype
        # bridges into business vertical's finance_acct reviewer; using
        # the credit / underwriting reviewer as the closest finance-side
        # match until a finance-audit archetype reviewer ships
        # (Phase 3 Batch 5 — gap-closing).
        "audit_walkthrough_memo": "credit",
        "impairment_testing_memo": "credit",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "asset_management_report": "research",
        "audit_memo": "credit",
        "capital_call_memo": "ma",
        "capital_markets_memo": "ecm-dcm",
        "carve_out_operating_plan": "ma",
        "confidential_information_memorandum": "ma",
        "cost_breakdown_analysis": "research",
        "dcf_valuation_memo": "ma",
        "esop_valuation_memo": "ma",
        "flash_report": "research",
        "forecast_model_narrative": "research",
        "fund_strategy_memo": "research",
        "ib_selling_memorandum": "research",
        "ipo_readiness_memo": "ecm-dcm",
        "management_presentation": "research",
        "pcap_statement": "research",
        "periodic_securities_report_memo": "research",
        "portfolio_review_memo": "research",
        "precedent_transactions_memo": "research",
        "premium_audit_memo": "credit",
        "quality_of_earnings_memo": "research",
        "quarterly_earnings_analysis": "research",
        "recapitalization_memo": "research",
        "sotp_valuation_memo": "ma",
        "teaser_document": "research",
        "trading_comps_analysis": "research",
        "transaction_summary_memo": "research",
        "treasury_review": "research",
    },
    # Commercial Real Estate — three archetypes (underwriting / debt /
    # asset_mgmt). Archetype reviewer YAMLs are forward-compatible:
    # when an archetype specialist like system-reviewer-commercial-re-
    # underwriting ships, the lookup routes to it; until then, the
    # existing system-reviewer-commercial-re catches the fallback.
    "commercial_real_estate": {
        # Underwriting — acquisition, valuation, IC-memo, waterfall,
        # tax abatement (fiscal impact on underwriting).
        "cre_investment_memo": "underwriting",
        "cre_valuation": "underwriting",
        "acquisition_pipeline_summary": "underwriting",
        "cre_waterfall_promote": "underwriting",
        "cre_tax_abatement": "underwriting",
        # Phase 3 Batch 10 — net lease + sale-leaseback. Routes to
        # underwriting archetype (cap-rate + tenant-credit underwriting
        # methodology).
        "net_lease_memo": "underwriting",
        # Debt — debt-placement memos.
        "cre_debt_placement": "debt",
        # 2026-06-12 — lender-side credit memo + credit analysis (the
        # cre-credit-memo wedge agent, underwriting archetype). Without
        # these entries both types fell through to the vertical
        # reviewer instead of the underwriting specialist.
        "credit_memo": "underwriting",
        "credit_analysis": "underwriting",
        # Phase 3 Batch 10 — workout + receivership + CMBS. Routes to
        # debt archetype (lender / servicer engagement + recovery
        # analysis).
        "cre_workout_memo": "debt",
        # Asset management — ongoing stewardship + leasing + zoning.
        "asset_business_plan": "asset_mgmt",
        "lease_abstract": "asset_mgmt",
        "rental_yield_report": "asset_mgmt",
        "zoning_and_entitlements_memo": "asset_mgmt",
        # Development feasibility + construction draw (Phase 3
        # Batch 6 — gap-closing). Both route to underwriting archetype
        # (acquisition + development underwriting share methodology).
        "development_feasibility_memo": "underwriting",
        "construction_draw_analysis": "debt",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "argus_cash_flow_summary": "underwriting",
        "asset_management_report": "asset_mgmt",
        "broker_proposal": "underwriting",
        "cam_reconciliation_narrative": "asset_mgmt",
        "condo_conversion_analysis": "underwriting",
        "disposition_memo": "underwriting",
        "entitlement_risk_memo": "underwriting",
        "estoppel_certificate_review": "underwriting",
        "property_management_report": "underwriting",
        "property_tour_memo": "underwriting",
        "rent_roll_analysis": "asset_mgmt",
        "rfp_response": "underwriting",
        "tenant_credit_review": "asset_mgmt",
        "underwriting_memo": "underwriting",
    },
    # Residential Real Estate — three archetypes (listing / buyer_side
    # / tx_coord). Archetype reviewer YAMLs shipped Wave 5.
    "residential_real_estate": {
        # Listing-agent work — CMA, listing presentation, appraisal
        # rebuttal when the listing side is responding.
        "cma": "listing",
        "listing_presentation": "listing",
        "residential_appraisal_narrative": "listing",
        # Buyer-side work — buyer market analysis, offer-strategy,
        # buyer consultation, pre-approval / financing memo,
        # contingency strategy, inspection-negotiation strategy.
        "buyer_market_analysis": "buyer_side",
        "buyer_offer_strategy": "buyer_side",
        "buyer_consultation_summary": "buyer_side",
        "buyer_preapproval_financing_memo": "buyer_side",
        "buyer_contingency_strategy": "buyer_side",
        "buyer_inspection_negotiation": "buyer_side",
        # Transaction coordinator work — inspection + title reviews.
        "residential_inspection_review": "tx_coord",
        "residential_title_commitment_review": "tx_coord",
        # Foreclosure / REO specialist (Phase 3 Batch 5 — gap-closing).
        # Routes to tx_coord archetype as closest fit (transaction-
        # mechanics-heavy, lender / servicer coordination similar to
        # title-curative work).
        "foreclosure_reo_memo": "tx_coord",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "buyer_counseling_memo": "buyer_side",
        "buyer_presentation": "buyer_side",
        "closing_checklist": "tx_coord",
        "closing_timeline_memo": "tx_coord",
        "farm_area_market_report": "listing",
        "hoa_review_memo": "tx_coord",
        "listing_agent_brief": "listing",
        "loan_modification_memo": "tx_coord",
        "market_study_memo": "tx_coord",
        "mortgage_pre_approval_review": "tx_coord",
        "mortgage_scenario_analysis": "tx_coord",
        "offer_strategy_memo": "buyer_side",
        "open_house_plan": "listing",
        "refinance_analysis_memo": "tx_coord",
        "relocation_referral_package": "tx_coord",
        "rental_yield_report": "tx_coord",
        "seller_disclosure_statement": "tx_coord",
    },
    # Insurance — four archetypes (p_c / l_h / reinsurance / claims).
    # Archetype reviewer YAMLs forward-compatible (Phase 3 Batch 4).
    "insurance": {
        # Reinsurance — treaty reviews + retrocession analysis.
        "reinsurance_treaty_memo": "reinsurance",
        # Phase 3 Batch 9 — ILS / cat bonds + sidecars + collateralised
        # reinsurance. Routes to reinsurance archetype.
        "ils_cat_bond_memo": "reinsurance",
        # Claims — book-level reserve analysis + cat-model commentary
        # drive reinsurance purchasing + underwriting; route to
        # claims archetype reviewer when it ships.
        "claims_report": "claims",
        "claims_reserve_analysis": "claims",
        "cat_model_commentary": "p_c",
        # Primary P&C — coverage opinions, underwriting memos.
        "coverage_opinion": "p_c",
        "coverage_gap_analysis": "p_c",
        # Phase 3 Batch 9 — workers comp + commercial fleet + cyber +
        # agriculture + energy + professional liability + D&O +
        # environmental + marine. All route to p_c archetype as
        # primary fit (commercial / specialty P&C).
        "workers_comp_memo": "p_c",
        "commercial_fleet_memo": "p_c",
        "cyber_insurance_memo": "p_c",
        "agriculture_insurance_memo": "p_c",
        "energy_insurance_memo": "p_c",
        "professional_liability_memo": "p_c",
        "directors_officers_memo": "p_c",
        "environmental_insurance_memo": "p_c",
        "marine_insurance_memo": "p_c",
        # Life + health — actuarial work.
        "actuarial_report": "l_h",
        # Phase 3 Batch 9 — life settlement + viatical + group health
        # TPA. Both route to l_h archetype.
        "life_settlement_memo": "l_h",
        "group_health_tpa_memo": "l_h",
        # Producer + commission ops (Phase 3 Batch 5 — gap-closing).
        # Distribution-side ops; routes to p_c archetype as closest
        # fit (distribution + commercial-license-handling overlap).
        "producer_commission_ops_memo": "p_c",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "bad_faith_defense_memo": "claims",
        "broker_opinion_of_value": "p_c",
        "broker_submission_package": "p_c",
        "claims_adjustment_narrative": "claims",
        "coverage_opinion_memo": "claims",
        "d_and_o_application_package": "p_c",
        "exposure_analysis_memo": "p_c",
        "fraud_investigation_report": "p_c",
        "incident_response_plan": "p_c",
        "loss_run_analysis": "claims",
        "policy_wording_analysis": "p_c",
        "retrocession_placement_memo": "p_c",
        "solvency_capital_memo": "p_c",
    },
    # Consulting — three archetypes (strategy / ops / digital).
    # Archetype reviewer YAMLs forward-compatible.
    "consulting": {
        # Strategy engagements — slide builders, case-team briefs,
        # expert synthesis all support strategy archetype as default.
        "mbb_slide": "strategy",
        "case_team_brief": "strategy",
        "expert_network_synthesis": "strategy",
        "benchmark_study": "strategy",
        "client_proposal": "strategy",
        # Phase 3 Batch 10 — pricing strategy. Routes to strategy
        # archetype (pricing methodology + segmentation + EVC
        # analysis is strategic-decision driven).
        "consulting_pricing_strategy_memo": "strategy",
        # Org redesign (Phase 3 Batch 6 — gap-closing). Routes to
        # ops archetype as primary fit (organisation-effectiveness +
        # operating-model design).
        "org_redesign_memo": "ops",
        # Phase 3 Batch 10 — supply chain strategy. Routes to ops
        # archetype (S&OP + procurement + logistics + inventory
        # = operations excellence).
        "supply_chain_strategy_memo": "ops",
        # Phase 3 Batch 10 — PE value-creation. Routes to digital
        # archetype (transformation + 100-day plan + EBITDA bridge
        # methodology aligns with digital-transformation reviewer
        # discipline).
        "pe_value_creation_memo": "digital",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "capability_gap_assessment": "ops",
        "change_story_narrative": "ops",
        "competitive_battlecard": "strategy",
        "executive_summary_deck": "strategy",
        "gap_analysis": "strategy",
        "growth_strategy_memo": "strategy",
        "gtm_strategy_memo": "strategy",
        "hundred_day_plan": "strategy",
        "industry_study": "strategy",
        "market_study_memo": "strategy",
        "operating_model_design": "ops",
        "org_design_document": "strategy",
        "positioning_doc": "strategy",
        "pricing_strategy_memo": "strategy",
        "rfp_response": "strategy",
        "stakeholder_map": "strategy",
        "strategic_recommendation": "strategy",
        "target_state_design": "strategy",
        "transformation_roadmap": "strategy",
        "value_capture_plan": "strategy",
    },
    # Marketing — two archetypes (brand / performance). Archetype
    # reviewer YAMLs forward-compatible. Marketing is slacked per
    # the 7-at-10x plan; archetype split kept for future growth.
    "marketing": {
        "brand_audit": "brand",
        "brand_strategy_document": "brand",
        "creative_brief": "brand",
        "campaign_plan": "performance",
        "seo_audit": "performance",
        "content_strategy": "performance",
        # PR plan + crisis communications (Phase 3 Batch 6 — gap-
        # closing). PR plan = brand archetype (corporate
        # communications + thought leadership). Crisis comms =
        # brand archetype (reputational stewardship).
        "pr_plan": "brand",
        "crisis_communications_plan": "brand",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "brand_guidelines_doc": "brand",
        "content_calendar": "performance",
        "customer_journey_map": "performance",
        "customer_segmentation_study": "performance",
        "growth_model": "performance",
        "growth_strategy_memo": "performance",
        "industry_study": "performance",
        "launch_plan": "performance",
        "market_study_memo": "performance",
        "media_plan": "performance",
        "messaging_architecture": "brand",
        "performance_report_marketing": "performance",
        "positioning_doc": "brand",
        "press_release": "performance",
        "segmentation_study": "performance",
        "web_analytics_report": "performance",
    },
    # Business Operations — three archetypes (hr_people /
    # finance_acct / ops). Archetype reviewer YAMLs forward-
    # compatible.
    "business": {
        # Finance + accounting work — SOX / ICFR, audit, controls.
        "sox_narrative": "finance_acct",
        "audit_memo": "finance_acct",
        # HR / people — HR policies, hiring briefs, org plans.
        "hr_policy": "hr_people",
        # Ops / compliance policies — generic business policies.
        "policy_draft": "ops",
        "policy_analysis": "ops",
        "vendor_management_policy": "ops",
        "business_continuity_plan": "ops",
        # Change management orchestration + program portfolio
        # management (Phase 3 Batch 6 — gap-closing). Both route
        # to ops archetype as closest fit (operational execution
        # + governance discipline).
        "change_management_orchestration_memo": "ops",
        "program_portfolio_memo": "ops",
        # 2026-05-11 — auto-extended archetype map (reviewer-tier coverage).
        "business_case_memo": "finance_acct",
        "change_management_plan": "ops",
        "change_plan": "ops",
        "change_story_narrative": "ops",
        "client_proposal": "ops",
        "compensation_review_memo": "hr_people",
        "compliance_memo": "ops",
        "current_state_assessment": "ops",
        "data_retention_policy": "ops",
        "kpi_scorecard_memo": "finance_acct",
        "market_study_memo": "ops",
        "operational_review": "ops",
        "performance_report": "ops",
        "performance_review_document": "hr_people",
        "process_documentation": "ops",
        "procurement_analysis": "ops",
        "project_charter": "ops",
        "quarterly_business_review": "finance_acct",
        "regulatory_compliance_memo": "ops",
        "rfp_document": "ops",
        "standard_operating_procedure": "ops",
        "steering_committee_update": "ops",
        "talent_review": "hr_people",
        "vendor_risk_assessment": "ops",
    },
}


def _resolve_archetype(
    industry: str | None, artifact_type: str | None,
) -> str | None:
    """Map (industry, artifact_type) to an archetype slug, or ``None``
    if no archetype specialist exists for this combination.

    ``None`` is the signal for "fall through to the vertical reviewer" —
    not a bug, just the explicit absence of an archetype mapping.
    """
    if not industry or not artifact_type:
        return None
    table = ARTIFACT_TYPE_TO_ARCHETYPE.get(industry.lower())
    if not table:
        return None
    return table.get(artifact_type.lower())


class ReviewerSetupError(RuntimeError):
    """Raised when the reviewer pipeline is misconfigured — specifically
    when the generic ``system-reviewer`` YAML is not loadable from the
    registry. Caught by :func:`review_artifact` and converted to a
    fail-open ``ReviewerVerdict(passed=True, parse_failed=True)`` so
    artifact delivery is never blocked, but the counter tick surfaces
    the deploy bug.
    """


class ReviewerContractError(RuntimeError):
    """Raised when a reviewer verdict violates its own contract —
    specifically ``passed=False`` with no blocking/major issues. The
    Phase 1 B8 patch ticked a counter and silently flipped the
    verdict to pass; Remediation Phase 2b (final step) promotes the
    pattern to a typed error so ``review_artifact`` attributes it to
    the ``contradiction`` failure class and returns ``not_reviewed``
    (fail-open). Never blocks delivery — just makes the contradiction
    observable end-to-end rather than hidden behind a flip.
    """


def _record_reviewer_failure_class(failure_class: str) -> None:
    """Best-effort counter tick for Remediation A2 / Phase 2a reviewer
    failure attribution. ``failure_class``:
    outage_timeout | outage_network | outage_5xx | outage_other |
    parse_failed | industry_specialist_missing | yaml_missing |
    contradiction.

    PR4.G1 — the historical ``outage`` bucket is now split four ways
    (timeout / network / 5xx / other) so a flapping provider is
    distinguishable from a total outage on the same dashboard."""
    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_failure_class,
        )
        record_artifact_reviewer_failure_class(failure_class=failure_class)
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass


def _classify_reviewer_outage(exc: BaseException) -> str:
    """Map an exception raised during the reviewer LLM call to one of
    the ``outage_*`` failure classes. Optional dependency imports
    are guarded so a missing httpx / aiohttp doesn't break the
    classifier."""
    import asyncio as _asyncio
    if isinstance(exc, _asyncio.TimeoutError):
        return "outage_timeout"
    # httpx / aiohttp connect + timeout types — guard import in case
    # the deps aren't present in the call-site environment.
    try:
        import httpx as _httpx
        if isinstance(exc, _httpx.TimeoutException):
            return "outage_timeout"
        if isinstance(exc, _httpx.ConnectError):
            return "outage_network"
        if isinstance(exc, _httpx.HTTPStatusError):
            try:
                code = exc.response.status_code
            # rationale: defensive read of a third-party exception
            # attribute — exc.response may be None or malformed.
            except Exception:
                code = None
            if code is not None and 500 <= code < 600:
                return "outage_5xx"
    except ImportError:
        pass
    try:
        import aiohttp as _aiohttp
        if isinstance(exc, _aiohttp.ClientConnectorError):
            return "outage_network"
    except ImportError:
        pass
    # Fall back: try to read a status_code attribute for SDKs that
    # raise their own 5xx wrappers (anthropic / openai).
    code = getattr(getattr(exc, "response", None), "status_code", None)
    if code is None:
        code = getattr(exc, "status_code", None)
    if isinstance(code, int) and 500 <= code < 600:
        return "outage_5xx"
    return "outage_other"


def _pick_reviewer_agent_id(
    industry: str | None,
    artifact_type: str | None = None,
) -> str:
    """Resolve which reviewer YAML to load for this (industry, artifact_type).

    Lookup order (T-AE Phase 0 P0.7):

      1. ``system-reviewer-{industry}-{archetype}`` when the artifact_type
         maps to an archetype in :data:`ARTIFACT_TYPE_TO_ARCHETYPE` AND
         the archetype YAML is loaded in the registry.
      2. ``system-reviewer-{industry}`` — the existing vertical reviewer.
      3. ``system-reviewer`` — the generic fallback.

    The archetype layer is strictly additive — an archetype-specialist
    that isn't loaded falls through quietly to the vertical reviewer
    (no counter tick; that is expected during a phased archetype
    rollout). A vertical specialist that isn't loaded DOES tick
    ``industry_specialist_missing`` — that is a deploy bug, since every
    vertical reviewer is supposed to ship by default.
    """
    if not industry:
        return REVIEWER_AGENT_ID

    try:
        from cyrenza.agents.registry import get_registry
        registry = get_registry()
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        registry = None

    # Step 1 — archetype specialist (optional, graceful fallback).
    archetype = _resolve_archetype(industry, artifact_type)
    if archetype and registry is not None:
        vertical_slug = INDUSTRY_REVIEWER_AGENT_IDS.get(industry, "").replace(
            "system-reviewer-", "", 1,
        )
        if vertical_slug:
            # agent_ids are hyphens-only (naming convention); hyphenate the
            # archetype slug so archetype "asset_mgmt" -> "...-asset-mgmt".
            archetype_slug = archetype.replace("_", "-")
            archetype_agent_id = (
                f"system-reviewer-{vertical_slug}-{archetype_slug}"
            )
            if registry.get(archetype_agent_id):
                return archetype_agent_id
            # Archetype specialist expected per the mapping but not
            # loaded — this is NOT the same as industry_specialist_missing
            # because the archetype layer is phased-rollout. Debug-log
            # only; no counter tick (that would false-positive during
            # the rollout).
            logger.debug(
                "reviewer_archetype_specialist_missing",
                industry=industry,
                artifact_type=artifact_type,
                archetype=archetype,
                expected_agent_id=archetype_agent_id,
                falling_through_to=INDUSTRY_REVIEWER_AGENT_IDS.get(industry),
            )

    # Step 2 — vertical specialist.
    specialised = INDUSTRY_REVIEWER_AGENT_IDS.get(industry)
    if not specialised:
        return REVIEWER_AGENT_ID
    if registry is not None and registry.get(specialised):
        return specialised

    # Step 3 — generic fallback (vertical specialist missing).
    _record_reviewer_failure_class("industry_specialist_missing")
    logger.warning(
        "reviewer_industry_specialist_missing",
        industry=industry,
        expected_agent_id=specialised,
        using=REVIEWER_AGENT_ID,
    )
    return REVIEWER_AGENT_ID


# Severity vocabulary — ordered low → high.
SEVERITY_ORDER: tuple[str, ...] = ("minor", "major", "blocking")
RETRY_TRIGGER_SEVERITY = "major"   # retry when any issue is >= major

# 2026-05-19 — generic-flag suppression. A reviewer issue is only
# allowed to BLOCK delivery / trigger a costly synthesis retry if it
# is actionable: it must point at a specific place AND cite concrete
# evidence. Issues that are just hedges ("needs more clarity",
# "unclear methodology", location "General") were flipping passed=False,
# burning a retry at an escalated tier, and surfacing scary-but-useless
# banners to users. Such issues are DOWNGRADED to ``minor`` (kept for
# audit, never block) rather than dropped, so a genuine-but-poorly-worded
# problem isn't silently lost. An issue is considered "anchored" — and
# therefore never generic — if its description carries a number, a
# quoted span, or a structural reference (section/page/table/clause…).
_BARE_LOCATION = frozenset({
    "", "general", "overall", "document", "the document", "artifact",
    "the artifact", "throughout", "various", "n/a", "na", "none",
    "entire document", "whole document", "multiple sections",
    "several sections", "all sections", "global",
})

_GENERIC_DESC_RE = re.compile(
    r"\b(?:"
    r"unclear|ambiguous|vague"
    r"|needs?\s+(?:more\s+)?(?:clarity|detail|specificity|context|work|polish)"
    r"|lacks?\s+(?:clarity|detail|specificity|depth|rigou?r|precision)"
    r"|insufficient(?:ly)?\s+(?:detail|specific|clear|rigor)"
    r"|missing\s+(?:information|detail|context|specificity)"
    r"|could\s+be\s+(?:clearer|improved|stronger|tightened|more\s+\w+)"
    r"|improve\s+(?:the\s+)?(?:clarity|flow|structure|readability|quality)"
    r"|too\s+(?:generic|vague|brief|general|high[\s-]level)"
    r"|not\s+(?:specific|detailed)\s+enough"
    r"|consider\s+(?:revising|expanding|adding\s+more)"
    r"|more\s+(?:detail|context|specificity)\s+(?:is\s+)?needed"
    r"|generally\s+(?:weak|lacking)|overall\s+quality"
    r")\b",
    re.IGNORECASE,
)

_ANCHOR_RE = re.compile(
    r"\d|[\"'“”‘’]|\b(?:section|sec\.|page|p\.|para(?:graph)?|"
    r"table|figure|fig\.|line|row|column|col\.|appendix|exhibit|"
    r"schedule|clause|step|heading|footnote|§)\b",
    re.IGNORECASE,
)


def _is_generic_issue(location: str, description: str) -> bool:
    """True when an issue lacks a specific location AND concrete
    evidence — i.e. it cannot drive an actionable synthesis retry.

    Anchored descriptions (a number, a quoted span, or a structural
    reference) are never generic, regardless of wording. An issue is
    generic when it has no anchor and either the location is a bare
    label / empty, the description is empty, or the description is a
    pure hedge phrase.
    """
    loc = (location or "").strip().lower()
    desc = (description or "").strip()
    if _ANCHOR_RE.search(desc):
        return False
    if not desc:
        return True
    if loc in _BARE_LOCATION:
        return True
    return bool(_GENERIC_DESC_RE.search(desc))


@dataclass
class ReviewIssue:
    severity: str           # minor | major | blocking
    location: str = ""
    description: str = ""
    suggested_fix: str = ""
    code: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "location": self.location,
            "description": self.description,
            "suggested_fix": self.suggested_fix,
            "code": self.code,
        }


@dataclass
class ReviewerVerdict:
    """Outcome of one reviewer call.

    Capability 2 (audit follow-up) — two additional graded dimensions
    that raise the reviewer's ceiling beyond pass/fail:

      * ``conviction_score`` (0–10) — does the artifact commit to a
        recommendation, or does it lay out options and hedge? High
        scores reward explicit calls ("approve at 1.45× DSCR",
        "decline until covenant is tightened"); low scores flag
        summarisation-without-stance.
      * ``specificity_score`` (0–10) — does the artifact cite specific
        numbers, dates, and named entities, or does it use vague
        phrases ("significant risk", "several sources suggest")?
        High scores reward precision.

    Both scores are ``None`` when the reviewer did not emit them
    (parse failure, legacy reviewer prompts, older rows). Absence is
    always a valid state; the quality gate only penalises when a
    score is present AND below threshold.

    The scores carry their own short explanations so the FE can
    surface *why* an artifact scored what it did without re-running
    the reviewer.
    """
    passed: bool
    issues: list[ReviewIssue] = field(default_factory=list)
    reviewer_model: str = ""
    parse_failed: bool = False
    raw_text: str = ""
    conviction_score: int | None = None
    conviction_rationale: str = ""
    specificity_score: int | None = None
    specificity_rationale: str = ""

    @property
    def has_blocking_or_major(self) -> bool:
        return any(
            i.severity in {"blocking", "major"} for i in self.issues
        )

    def filtered_for_retry(self) -> list[ReviewIssue]:
        """Issues the synthesis retry should address (>= major)."""
        return [i for i in self.issues if i.severity in {"blocking", "major"}]

    def to_storage_payload(self) -> list[dict[str, Any]]:
        """JSONB payload persisted to ``ArtifactRow.review_issues``."""
        return [i.to_dict() for i in self.issues]

    def scores_payload(self) -> dict[str, Any]:
        """Optional JSONB payload for the conviction/specificity
        scores. Returns an empty dict when neither score is set so
        callers can omit the metadata rather than write nulls."""
        out: dict[str, Any] = {}
        if self.conviction_score is not None:
            out["conviction_score"] = int(self.conviction_score)
            if self.conviction_rationale:
                out["conviction_rationale"] = self.conviction_rationale[:500]
        if self.specificity_score is not None:
            out["specificity_score"] = int(self.specificity_score)
            if self.specificity_rationale:
                out["specificity_rationale"] = self.specificity_rationale[:500]
        return out


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def _resolve_primary_tier(artifact_type: str) -> str:
    """R2 — compute the primary reviewer tier for this artifact type.

    Respects the ``reviewer_tier_override_enabled`` kill-switch: when
    off, behave like pre-R2 and pin to ``expert``. When on, defer to
    the per-type map in :mod:`reviewer_tier_map`.
    """
    try:
        settings = get_settings()
        if not getattr(settings, "reviewer_tier_override_enabled", True):
            return "expert"
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        return "expert"
    from cyrenza.tools.artifact_synthesis.reviewer_tier_map import (
        resolve_reviewer_tier,
    )
    return resolve_reviewer_tier(artifact_type)


async def _one_reviewer_pass_with_tier(
    *,
    artifact_text: str,
    artifact_type: str,
    audience: str,
    sources_summary: str,
    industry: str | None,
    tier: str,
    prior_firm_artifacts_summary: str = "",
) -> ReviewerVerdict:
    """Run a single reviewer pass at an explicit tier and return the
    :class:`ReviewerVerdict`. Fail-open semantics are preserved —
    any error (setup, outage, parse) returns a ``not_reviewed`` style
    verdict rather than raising, so both the primary call and the
    shadow-sample call share identical error handling.

    ``prior_firm_artifacts_summary`` (optional) is a pre-formatted
    summary of firm-generated artifacts on the same matter / client /
    topic, retrieved from firm-knowledge with
    ``source_type=firm_generated``. The reviewer uses it to perform the
    SELF-CONTRADICTION check; absence is treated as N/A (no contradiction
    issue raised when no prior artifacts retrieved)."""
    try:
        raw, model_id = await _call_reviewer(
            artifact_text=artifact_text,
            artifact_type=artifact_type,
            audience=audience,
            sources_summary=sources_summary,
            industry=industry,
            default_tier=tier,
            prior_firm_artifacts_summary=prior_firm_artifacts_summary,
        )
    except ReviewerSetupError as e:
        logger.error("reviewer_setup_error", error=str(e)[:300], tier=tier)
        return ReviewerVerdict(
            passed=True, parse_failed=True, reviewer_model="setup_error",
        )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception as e:
        failure_class = _classify_reviewer_outage(e)
        _record_reviewer_failure_class(failure_class)
        logger.warning(
            "reviewer_call_failed",
            failure_class=failure_class,
            error=str(e)[:300],
            error_type=e.__class__.__name__,
            tier=tier,
        )
        return ReviewerVerdict(
            passed=True, parse_failed=True, reviewer_model="error",
        )
    try:
        return _parse_reviewer_output(raw, reviewer_model=model_id)
    except ReviewerContractError as e:
        logger.info("reviewer_contract_error_fail_open", error=str(e)[:200])
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=model_id or "contract_error", raw_text=raw,
        )


def _classify_shadow_diff(
    primary: ReviewerVerdict, shadow: ReviewerVerdict,
) -> str:
    """R2 — compare primary (cheap) vs shadow (expert) verdicts and
    return the diff outcome label. Semantics (primary = new tier):

    * ``parse_differ`` — exactly one of the two parsed cleanly
    * ``new_missed_blocking`` — shadow caught a blocking issue the
      primary didn't (the alarm)
    * ``new_missed_major`` — shadow caught a major issue the primary
      didn't (less urgent, still notable)
    * ``new_caught_extra`` — primary caught any issue shadow didn't
      (information only — primary isn't necessarily wrong)
    * ``agree`` — the two verdicts have the same severity profile
    """
    if primary.parse_failed != shadow.parse_failed:
        return "parse_differ"

    primary_sevs = {i.severity for i in primary.issues}
    shadow_sevs = {i.severity for i in shadow.issues}

    shadow_blocking = any(i.severity == "blocking" for i in shadow.issues)
    primary_blocking = any(i.severity == "blocking" for i in primary.issues)
    if shadow_blocking and not primary_blocking:
        return "new_missed_blocking"

    shadow_major = any(i.severity == "major" for i in shadow.issues)
    primary_major = any(i.severity == "major" for i in primary.issues)
    if shadow_major and not primary_major:
        return "new_missed_major"

    if primary_sevs - shadow_sevs:
        return "new_caught_extra"

    return "agree"


async def review_artifact(
    *,
    artifact_text: str,
    artifact_type: str,
    audience: str,
    sources_summary: str = "",
    tenant_id: str | None = None,
    industry: str | None = None,
    prior_firm_artifacts_summary: str = "",
) -> ReviewerVerdict:
    """Run the reviewer agent. Returns :class:`ReviewerVerdict` even
    on failure — caller branches on ``parse_failed``.

    R2 — chooses the reviewer tier per artifact type and optionally
    runs a parallel expert-tier shadow pass for diff instrumentation.
    The primary verdict is the one returned; the shadow result only
    drives the ``cyrenza_reviewer_shadow_diff_total`` counter.

    ``prior_firm_artifacts_summary`` (optional, added 2026-04 with the
    Verification-Before-Denial guardrail) is a pre-formatted summary of
    firm-generated artifacts on the same matter / client / topic. The
    reviewer uses it to perform the SELF-CONTRADICTION check (issue code
    ``prior_firm_work_contradiction``). Absence = N/A; the caller is the
    artifact synthesis pipeline which retrieves matching firm-generated
    artifacts via :mod:`cyrenza.knowledge.retrieval` before invoking the
    reviewer."""
    if not (artifact_text or "").strip():
        return ReviewerVerdict(passed=True, parse_failed=False)

    primary_tier = _resolve_primary_tier(artifact_type)

    # Tick tier-used so dashboards show which tier actually ran.
    try:
        from cyrenza.observability.metrics import record_reviewer_tier_used
        record_reviewer_tier_used(
            artifact_type=artifact_type or "unknown",
            tier=primary_tier,
        )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass

    # Decide whether to shadow. Only makes sense when primary != expert
    # — if we'd already be running expert as primary, a shadow would
    # be pure duplication.
    do_shadow = False
    sample_rate = 0.0
    if primary_tier != "expert":
        try:
            sample_rate = float(
                getattr(get_settings(), "reviewer_shadow_sample_rate", 0.0)
            )
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            sample_rate = 0.0
        if sample_rate > 0.0:
            import random as _random
            do_shadow = _random.random() < sample_rate

    if do_shadow:
        import asyncio as _asyncio
        primary_verdict, shadow_verdict = await _asyncio.gather(
            _one_reviewer_pass_with_tier(
                artifact_text=artifact_text,
                artifact_type=artifact_type,
                audience=audience,
                sources_summary=sources_summary,
                industry=industry,
                tier=primary_tier,
                prior_firm_artifacts_summary=prior_firm_artifacts_summary,
            ),
            _one_reviewer_pass_with_tier(
                artifact_text=artifact_text,
                artifact_type=artifact_type,
                audience=audience,
                sources_summary=sources_summary,
                industry=industry,
                tier="expert",
                prior_firm_artifacts_summary=prior_firm_artifacts_summary,
            ),
        )

        # Diff + record — best-effort; diff never blocks delivery.
        try:
            from cyrenza.observability.metrics import (
                record_reviewer_shadow_diff,
                record_reviewer_shadow_sample_cost,
            )
            outcome = _classify_shadow_diff(primary_verdict, shadow_verdict)
            record_reviewer_shadow_diff(
                artifact_type=artifact_type or "unknown",
                outcome=outcome,
            )
            # Cost bound-check — crude estimate from artifact length.
            # Avoids coupling to the provider's actual usage so we're
            # not charging for a partial pass on error.
            try:
                from cyrenza.billing.preflight import estimate_request_cost
                est = estimate_request_cost(
                    tier="expert",
                    input_tokens=max(500, len(artifact_text) // 4),
                    output_tokens=500,
                )
                record_reviewer_shadow_sample_cost(
                    artifact_type=artifact_type or "unknown",
                    cost_usd=est,
                )
            # rationale: cost estimate is optional; any failure degrades silently
            except Exception:
                pass
            logger.info(
                "reviewer_shadow_diff",
                artifact_type=artifact_type,
                outcome=outcome,
                primary_tier=primary_tier,
            )
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass

        verdict = primary_verdict
    else:
        verdict = await _one_reviewer_pass_with_tier(
            artifact_text=artifact_text,
            artifact_type=artifact_type,
            audience=audience,
            sources_summary=sources_summary,
            industry=industry,
            tier=primary_tier,
            prior_firm_artifacts_summary=prior_firm_artifacts_summary,
        )

    # Metric ticks happen here so success + parse failure both count.
    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_issue_code,
            record_artifact_reviewer_issues,
            record_artifact_reviewer_passed,
        )
        record_artifact_reviewer_passed(
            passed=verdict.passed, parse_failed=verdict.parse_failed,
        )
        for issue in verdict.issues:
            record_artifact_reviewer_issues(severity=issue.severity)
            # Code-keyed tick (added with the Verification-Before-Denial
            # guardrail so prior_firm_work_contradiction surfaces in
            # dashboards without scanning JSONB).
            code = getattr(issue, "code", None) or ""
            if code:
                record_artifact_reviewer_issue_code(
                    code=code, severity=issue.severity,
                )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass
    if verdict.parse_failed:
        _record_reviewer_failure_class("parse_failed")
    return verdict


def build_retry_addendum(verdict: ReviewerVerdict) -> str:
    """Compose the patch instructions appended to the synthesis retry
    prompt. Includes only blocking + major issues — minor stays out."""
    actionable = verdict.filtered_for_retry()
    if not actionable:
        return ""
    parts = [
        "REVIEWER FEEDBACK — fix the following issues in this revision:",
    ]
    for i, issue in enumerate(actionable, 1):
        parts.append(
            f"{i}. [{issue.severity.upper()}] {issue.location}\n"
            f"   Problem: {issue.description}\n"
            f"   Fix: {issue.suggested_fix or '(reviewer did not propose a specific fix)'}"
        )
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# LLM call
# ---------------------------------------------------------------------------


_REVIEW_USER_TEMPLATE = (
    "ARTIFACT_TYPE: {artifact_type}\n"
    "AUDIENCE: {audience}\n"
    "\n"
    "ARTIFACT BODY:\n"
    "---\n"
    "{artifact_text}\n"
    "---\n"
    "\n"
    "SOURCES SUMMARY (the source material the artifact drew on):\n"
    "---\n"
    "{sources_summary}\n"
    "---\n"
    "\n"
    "PRIOR FIRM-GENERATED ARTIFACTS on the same matter / client / topic\n"
    "(retrieved from firm-knowledge with source_type=firm_generated):\n"
    "---\n"
    "{prior_firm_artifacts_summary}\n"
    "---\n"
    "\n"
    "Apply the review checklist. In addition to the standard checks,\n"
    "perform the SELF-CONTRADICTION check: scan the prior firm-generated\n"
    "artifacts above and confirm this new artifact does not contradict\n"
    "any of the firm's prior commitments, conclusions, or positions on\n"
    "the same matter / client / topic without explicitly noting and\n"
    "justifying the change. If you find such a contradiction, raise an\n"
    "issue with code='prior_firm_work_contradiction', severity='major',\n"
    "and a description that names the prior artifact + the specific\n"
    "claim that contradicts it. If no prior firm artifacts are listed\n"
    "above, the check is N/A — do not fabricate one.\n"
    "\n"
    "ISSUE SPECIFICITY — non-negotiable. Every issue you raise at\n"
    "severity 'blocking' or 'major' MUST be actionable:\n"
    "  1. location — a concrete anchor: a section heading, a numbered\n"
    "     paragraph, a table/figure/clause name, or a short quoted\n"
    "     span. NOT 'General', 'Overall', 'Throughout', 'The document'.\n"
    "  2. description — the specific claim/number/quote that is wrong\n"
    "     and why, grounded in the artifact or the sources above. NOT\n"
    "     'unclear', 'needs more detail', 'lacks specificity',\n"
    "     'could be clearer', 'missing information'.\n"
    "If you cannot give BOTH a specific location and concrete evidence,\n"
    "do not raise it as blocking/major — either omit it or file it as\n"
    "'minor'. A vague blocking/major issue is treated as non-actionable\n"
    "noise: it is downgraded automatically and wastes a synthesis retry.\n"
    "\n"
    "Return ONLY the fenced JSON verdict."
)


async def _call_reviewer(
    *, artifact_text: str, artifact_type: str, audience: str,
    sources_summary: str, industry: str | None = None,
    default_tier: str = "expert",
    prior_firm_artifacts_summary: str = "",
) -> tuple[str, str]:
    """One reviewer pass. Returns (raw_text, model_used).

    ``default_tier`` selects the reviewer tier when the loaded agent
    YAML doesn't pin its own ``model_id``. R2 — caller passes the
    tier resolved from the per-type map when the override flag is on;
    pre-R2 behaviour (``expert``) is preserved when the flag is off."""
    from cyrenza.agents.registry import get_registry
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import get_model, resolve_model
    from cyrenza.pipeline.prompt import build_system_prompt

    # Reviewers resolve their tier from the registry so concrete
    # model-ID strings stay out of this file. Pre-R2: always
    # ``expert``. R2: per-artifact-type map with ``expert`` pinned for
    # high-stakes types, ``advanced`` for everything else.
    _default_reviewer_model_id = resolve_model(default_tier).model_id

    try:
        registry = get_registry()
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception as exc:
        _record_reviewer_failure_class("yaml_missing")
        raise ReviewerSetupError(
            "Agent registry is not loadable; system-reviewer YAML "
            "cannot be resolved."
        ) from exc

    system_prompt: str
    model_id: str
    temperature = 0.0
    max_tokens = 2000

    reviewer_agent_id = _pick_reviewer_agent_id(
        industry, artifact_type=artifact_type,
    )
    agent = registry.get(reviewer_agent_id) if registry is not None else None
    if agent is None:
        # _pick_reviewer_agent_id already falls back to the generic
        # ``system-reviewer`` when a specialist is missing. Reaching
        # here means the GENERIC reviewer YAML is also missing — a
        # deploy bug. Previously the module fell through to a tiny
        # inline prompt that silently pretended to review; Remediation
        # A6 replaces that with a typed error + counter tick so the
        # artifact ships as ``not_reviewed`` (fail-open) rather than
        # ``reviewed-but-by-a-toy``.
        _record_reviewer_failure_class("yaml_missing")
        raise ReviewerSetupError(
            f"Reviewer agent '{reviewer_agent_id}' is not in the "
            "registry. The generic 'system-reviewer' YAML at "
            "cyrenza/agents/definitions/_system/reviewer.yaml MUST "
            "be present for artifact review to function."
        )
    system_prompt = build_system_prompt(agent.spec, [], {})
    model_cfg = agent.spec.get("model") or {}
    model_id = (
        model_cfg.get("model_id") if isinstance(model_cfg, dict) else None
    ) or _default_reviewer_model_id
    if isinstance(model_cfg, dict):
        try:
            temperature = float(model_cfg.get("temperature", 0.0))
        except (TypeError, ValueError):
            temperature = 0.0
        try:
            max_tokens = int(model_cfg.get("max_tokens", 2000))
        except (TypeError, ValueError):
            max_tokens = 2000

    user = _REVIEW_USER_TEMPLATE.format(
        artifact_type=artifact_type or "report",
        audience=audience or "internal_peer",
        artifact_text=artifact_text[:30_000],
        sources_summary=(sources_summary or "(no source summary provided)")[:8_000],
        prior_firm_artifacts_summary=(
            prior_firm_artifacts_summary
            or "(no prior firm-generated artifacts retrieved for this "
               "matter / client / topic — self-contradiction check is N/A)"
        )[:8_000],
    )
    model = get_model(model_id)

    # R1 — cache the reviewer system prompt. The specialist reviewer
    # YAMLs are 6K+ chars (above the 4K cache threshold) and run on
    # every artifact. build_cacheable_system_prompt no-ops on
    # sub-threshold prefixes and on providers that don't advertise
    # ``supports_prompt_cache``, so this is safe for any model.
    cacheable_system: Any = system_prompt
    if getattr(model, "supports_prompt_cache", False):
        from cyrenza.llm.cache_control import build_cacheable_system_prompt
        cacheable_system = build_cacheable_system_prompt(
            cached_prefix=system_prompt,
        )

    # Provider failover (Anthropic→OpenAI→Google). The editorial reviewer
    # must not silently degrade to review_status='not_reviewed' just because
    # one provider is down while others are healthy; the fail-open contract
    # only engages when EVERY provider fails (stream_with_fallback raises).
    parts: list[str] = []
    stream, _active_model, _active_provider = await stream_with_fallback(
        model=model, system_prompt=cacheable_system,
        messages=[{"role": "user", "content": user}],
        tools=None, temperature=temperature, max_tokens=max_tokens,
    )
    async for event in stream:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts).strip(), model.model_id


# ---------------------------------------------------------------------------
# Output parsing
# ---------------------------------------------------------------------------


_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL)


def _parse_reviewer_output(raw: str, *, reviewer_model: str) -> ReviewerVerdict:
    if not raw:
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )
    m = _FENCE_RE.search(raw)
    candidate = m.group("body") if m else raw
    candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)

    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )
    if not isinstance(data, dict):
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )

    raw_issues = data.get("issues") or []
    issues: list[ReviewIssue] = []
    downgraded_generic = False
    if isinstance(raw_issues, list):
        for it in raw_issues[:10]:   # cap at 10 per the prompt
            if not isinstance(it, dict):
                continue
            sev = str(it.get("severity") or "minor").strip().lower()
            if sev not in SEVERITY_ORDER:
                sev = "minor"
            loc = str(it.get("location") or "")[:200]
            desc = str(it.get("description") or "")[:1000]
            # Generic blocking/major issues never block delivery or
            # trigger a retry — downgrade to minor (kept for audit) and
            # record the suppression. Minor issues are left untouched.
            if sev in {"blocking", "major"} and _is_generic_issue(loc, desc):
                try:
                    from cyrenza.observability.metrics import (
                        record_artifact_reviewer_generic_rejected,
                    )
                    record_artifact_reviewer_generic_rejected(
                        original_severity=sev,
                    )
                # rationale: metrics best-effort; suppression must not raise
                except Exception:
                    pass
                logger.info(
                    "reviewer_generic_issue_downgraded",
                    original_severity=sev,
                    location=loc[:80],
                    description=desc[:160],
                )
                sev = "minor"
                downgraded_generic = True
            issues.append(ReviewIssue(
                severity=sev,
                location=loc,
                description=desc,
                suggested_fix=str(it.get("suggested_fix") or "")[:1000],
                code=str(it.get("code") or "")[:64],
            ))

    # Compute passed authoritatively from the issues — don't trust a
    # claimed ``passed: true`` when we see blocking/major issues.
    explicit_pass = bool(data.get("passed", True))
    has_blocking_or_major = any(
        i.severity in {"blocking", "major"} for i in issues
    )
    # When the only reason the reviewer returned passed=false was
    # blocking/major issues we just downgraded as generic, the verdict
    # is effectively a pass — the artifact ships clean. This is the
    # guard working as designed, NOT a verdict contradiction.
    if downgraded_generic and not has_blocking_or_major:
        explicit_pass = True
    passed = explicit_pass and not has_blocking_or_major

    # Remediation B8 — detect a verdict whose ``passed`` field
    # disagrees with the severity distribution of ``issues``. The two
    # contradictory shapes:
    #   * passed=true + at least one blocking/major issue (downgraded
    #     above to passed=false)
    #   * passed=false + zero blocking/major issues (silently flipped
    #     to passed=true)
    # Both shapes previously shipped without a signal. Phase 1 ticks a
    # counter and logs so ops can chart the rate; Phase 2b promotes
    # the second shape to a typed ReviewerContractError.
    if explicit_pass and has_blocking_or_major:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_reviewer_verdict_contradiction,
            )
            record_artifact_reviewer_verdict_contradiction()
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass
        _record_reviewer_failure_class("contradiction")
        logger.warning(
            "reviewer_verdict_contradiction",
            kind="passed_true_but_major_issue",
            issue_severities=sorted({i.severity for i in issues}),
        )
    elif (not explicit_pass) and not has_blocking_or_major:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_reviewer_verdict_contradiction,
            )
            record_artifact_reviewer_verdict_contradiction()
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass
        _record_reviewer_failure_class("contradiction")
        logger.warning(
            "reviewer_verdict_contradiction",
            kind="passed_false_but_no_major",
            issue_severities=sorted({i.severity for i in issues}) or ["<none>"],
        )
        # Remediation Phase 2b (final step) — promote to typed error.
        # The caller (review_artifact) catches ReviewerContractError
        # specifically and surfaces a fail-open ``not_reviewed``
        # verdict so the contradiction is observable end-to-end.
        raise ReviewerContractError(
            "Reviewer verdict contradiction: passed=false with no "
            "blocking/major issues."
        )

    # Capability 2 — optional graded dimensions. Parser tolerates
    # absence AND malformed values (out of range / non-int): each
    # failed extraction leaves the score as None so the quality gate
    # treats it as "not evaluated".
    conviction_score, conviction_rationale = _parse_graded_score(
        data.get("conviction_score"), data.get("conviction_rationale"),
    )
    specificity_score, specificity_rationale = _parse_graded_score(
        data.get("specificity_score"), data.get("specificity_rationale"),
    )

    return ReviewerVerdict(
        passed=passed,
        issues=issues,
        reviewer_model=reviewer_model,
        parse_failed=False,
        raw_text=raw[:8000],
        conviction_score=conviction_score,
        conviction_rationale=conviction_rationale,
        specificity_score=specificity_score,
        specificity_rationale=specificity_rationale,
    )


def _parse_graded_score(
    raw_score: Any, raw_rationale: Any,
) -> tuple[int | None, str]:
    """Coerce a graded 0..10 score + optional rationale from reviewer
    JSON output. Returns ``(None, "")`` when the score is absent,
    non-numeric, or out of range."""
    if raw_score is None:
        return None, ""
    try:
        score = int(raw_score)
    except (TypeError, ValueError):
        return None, ""
    if score < 0 or score > 10:
        return None, ""
    rationale = ""
    if isinstance(raw_rationale, str):
        rationale = raw_rationale.strip()[:500]
    return score, rationale
