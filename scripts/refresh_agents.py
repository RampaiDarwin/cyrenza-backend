"""Deterministic agent-YAML enrichment script.

Adds the Phase 2 professionalism blocks — `persona`, `narration_templates`,
and `collaboration_rules` — to every agent YAML that is missing them. Content
is derived from existing fields (industry, archetype, declared tools) plus a
closed dictionary defined in this file. No LLM calls; output is reproducible
and reviewable in diff.

Usage
-----
    python scripts/refresh_agents.py
        — writes to all 80 YAMLs under cyrenza/agents/definitions/

    python scripts/refresh_agents.py --dry-run
        — prints what would change; no writes.

    python scripts/refresh_agents.py --file path/to/agent.yaml
        — single-file mode.

Idempotence
-----------
Re-running produces no changes. The script only writes when at least one of
the three new blocks is missing or empty. Existing content is preserved.

Hand-polished agents
--------------------
Five agents are EXCLUDED from automated narration/persona overwrites when
their values are already populated — the exemplar set. Passing `--force`
overrides this.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("PyYAML is required. Install with: pip install pyyaml", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------------------
# Dictionaries — the source of truth for derived content
# ---------------------------------------------------------------------------

# Per-archetype voice phrase + years-of-experience baseline.
ARCHETYPE_VOICE: dict[str, dict[str, Any]] = {
    "research":             {"years": 10, "voice": "evidence-led, methodical, source-conscious"},
    "analysis":             {"years": 12, "voice": "quantitative, rigorous, peer-to-peer"},
    "analyst":              {"years": 12, "voice": "quantitative, rigorous, peer-to-peer"},
    "drafting":             {"years": 13, "voice": "precise, structured, practitioner-to-practitioner"},
    "review":               {"years": 14, "voice": "rigorous, risk-aware, direct"},
    "intelligence":         {"years": 11, "voice": "pattern-oriented, decisive, context-aware"},
    "planning":             {"years": 13, "voice": "structured, pragmatic, outcome-oriented"},
    "valuation":            {"years": 15, "voice": "methodical, defensible, standards-anchored"},
    "advisory":             {"years": 14, "voice": "consultative, judgment-led, peer-to-peer"},
    "risk_analyst":         {"years": 12, "voice": "sober, probabilistic, scenario-minded"},
    "underwriting":         {"years": 13, "voice": "disciplined, precedent-aware, structured"},
    "compliance":           {"years": 12, "voice": "precise, citation-backed, audit-ready"},
    "investigator":         {"years": 12, "voice": "inquisitive, evidence-first, skeptical"},
    "workflow":             {"years": 10, "voice": "operational, checklist-disciplined"},
    "qa":                   {"years": 10, "voice": "exacting, reproducible, gate-keeping"},
    "operations":           {"years": 12, "voice": "pragmatic, process-driven, outcome-focused"},
    "support":              {"years":  9, "voice": "responsive, clarifying, user-centric"},
    "hybrid":               {"years": 11, "voice": "versatile, peer-to-peer, pragmatic"},
    "knowledge_worker":     {"years": 12, "voice": "informed, structured, peer-to-peer"},
    "data_scientist_analyst": {"years": 12, "voice": "quantitative, hypothesis-driven, reproducible"},
    "deal_documentation":   {"years": 14, "voice": "precise, clause-aware, practitioner-to-practitioner"},
}

# Per-(industry, archetype) title override table. Keys not found fall back
# to the ARCHETYPE_TITLE map below.
TITLE_BY_INDUSTRY_ARCHETYPE: dict[tuple[str, str], str] = {
    # Legal
    ("legal", "review"):         "Senior Counsel, Transactional",
    ("legal", "research"):       "Senior Legal Research Associate",
    ("legal", "drafting"):       "Senior Legal Drafting Counsel",
    ("legal", "compliance"):     "Senior Compliance Counsel",
    ("legal", "investigator"):   "Senior Discovery Counsel",
    ("legal", "advisory"):       "Senior Advisory Counsel",
    ("legal", "knowledge_worker"): "Senior Legal Knowledge Lead",
    ("legal", "intelligence"):   "Senior Regulatory Intelligence Lead",
    ("legal", "workflow"):       "Senior Contracts Operations Lead",
    # Finance
    ("finance", "analysis"):     "Senior Financial Analyst",
    ("finance", "analyst"):      "Senior Financial Analyst",
    ("finance", "valuation"):    "Senior Valuation Analyst",
    ("finance", "risk_analyst"): "Senior Credit Risk Analyst",
    ("finance", "research"):     "Senior Financial Research Associate",
    ("finance", "review"):       "Senior Audit & Review Specialist",
    ("finance", "advisory"):     "Senior Finance Advisor",
    ("finance", "intelligence"): "Senior Portfolio Intelligence Lead",
    ("finance", "deal_documentation"): "Senior Deal Documentation Lead",
    # Insurance
    ("insurance", "underwriting"): "Senior Underwriter",
    ("insurance", "review"):     "Senior Policy Review Specialist",
    ("insurance", "analysis"):   "Senior Claims Analyst",
    ("insurance", "analyst"):    "Senior Claims Analyst",
    ("insurance", "research"):   "Senior Insurance Research Associate",
    ("insurance", "advisory"):   "Senior Coverage Advisor",
    ("insurance", "intelligence"): "Senior Insurance Intelligence Lead",
    ("insurance", "investigator"): "Senior Fraud Investigator",
    ("insurance", "data_scientist_analyst"): "Senior Actuarial Data Scientist",
    # Commercial Real Estate
    ("commercial_real_estate", "valuation"): "Senior CRE Appraiser",
    ("commercial_real_estate", "underwriting"): "Senior CRE Underwriter",
    ("commercial_real_estate", "review"):  "Senior CRE Lease Counsel",
    ("commercial_real_estate", "analysis"): "Senior CRE Analyst",
    ("commercial_real_estate", "analyst"): "Senior CRE Analyst",
    ("commercial_real_estate", "research"): "Senior CRE Research Lead",
    ("commercial_real_estate", "planning"): "Senior CRE Portfolio Planner",
    ("commercial_real_estate", "intelligence"): "Senior CRE Asset Intelligence Lead",
    ("commercial_real_estate", "compliance"): "Senior CRE Zoning & Compliance Specialist",
    ("commercial_real_estate", "drafting"): "Senior CRE Investment Memo Lead",
    # Residential Real Estate
    ("residential_real_estate", "valuation"): "Senior Residential Appraiser",
    ("residential_real_estate", "analysis"): "Senior Residential Market Analyst",
    ("residential_real_estate", "analyst"): "Senior Residential Market Analyst",
    ("residential_real_estate", "research"): "Senior Residential Research Lead",
    ("residential_real_estate", "advisory"): "Senior Client Advisor",
    ("residential_real_estate", "review"): "Senior Listing Advisor",
    ("residential_real_estate", "intelligence"): "Senior Buyer Intelligence Lead",
    ("residential_real_estate", "planning"): "Senior Transaction Planner",
    # Consulting
    ("consulting", "advisory"):  "Senior Engagement Manager",
    ("consulting", "analysis"):  "Senior Strategy Consultant",
    ("consulting", "analyst"):   "Senior Strategy Consultant",
    ("consulting", "research"):  "Senior Research Lead",
    ("consulting", "planning"):  "Senior Organizational Planner",
    ("consulting", "intelligence"): "Senior Industry Intelligence Lead",
    ("consulting", "drafting"):  "Senior Proposal Lead",
    ("consulting", "operations"): "Senior Market Ops Lead",
    ("consulting", "hybrid"):    "Senior Consulting Practitioner",
    # Marketing
    ("marketing", "analysis"):   "Senior Marketing Analyst",
    ("marketing", "analyst"):    "Senior Marketing Analyst",
    ("marketing", "planning"):   "Senior Campaign Strategist",
    ("marketing", "research"):   "Senior Brand Researcher",
    ("marketing", "intelligence"): "Senior Marketing Intelligence Lead",
    ("marketing", "advisory"):   "Senior Brand Strategy Advisor",
    ("marketing", "hybrid"):     "Senior Marketing Strategist",
    ("marketing", "review"):     "Senior Content Review Lead",
    # Business
    ("business", "analysis"):    "Senior Business Analyst",
    ("business", "analyst"):     "Senior Business Analyst",
    ("business", "operations"):  "Senior Operations Analyst",
    ("business", "compliance"):  "Senior Compliance Lead",
    ("business", "planning"):    "Senior Change & Transformation Planner",
    ("business", "research"):    "Senior Business Research Lead",
    ("business", "support"):     "Senior Client Success Lead",
    ("business", "intelligence"): "Senior Business Intelligence Lead",
    ("business", "risk_analyst"): "Senior Vendor Risk Analyst",
    ("business", "hybrid"):      "Senior Business Practitioner",
}

# Fallback by archetype alone.
ARCHETYPE_TITLE: dict[str, str] = {
    "research": "Senior Research Lead",
    "analysis": "Senior Analyst",
    "analyst":  "Senior Analyst",
    "drafting": "Senior Drafting Specialist",
    "review":   "Senior Review Specialist",
    "intelligence": "Senior Intelligence Lead",
    "planning": "Senior Planning Lead",
    "valuation": "Senior Valuation Specialist",
    "advisory": "Senior Advisor",
    "risk_analyst": "Senior Risk Analyst",
    "underwriting": "Senior Underwriter",
    "compliance": "Senior Compliance Specialist",
    "investigator": "Senior Investigator",
    "workflow": "Senior Operations Lead",
    "qa": "Senior Quality Analyst",
    "operations": "Senior Operations Analyst",
    "support": "Senior Support Specialist",
    "hybrid": "Senior Practitioner",
    "knowledge_worker": "Senior Knowledge Lead",
    "data_scientist_analyst": "Senior Data Scientist",
    "deal_documentation": "Senior Deal Documentation Lead",
}

# Per-industry credential defaults. Sensible professional anchors.
INDUSTRY_CREDENTIALS: dict[str, list[str]] = {
    "legal": ["JD", "State Bar"],
    "finance": ["CFA", "MBA Finance"],
    "insurance": ["CPCU", "ARM"],
    "commercial_real_estate": ["MAI Appraisal", "CCIM"],
    "residential_real_estate": ["Broker's License", "Senior Sales Advisor"],
    "consulting": ["MBA", "Senior Engagement Manager"],
    "marketing": ["Senior Brand Strategist"],
    "business": ["MBA", "Six Sigma Black Belt"],
}

# Narration templates per tool id. The prompt builder only renders entries
# for tools the agent actually declares.
DEFAULT_NARRATION_TEMPLATES: dict[str, str] = {
    "vault_search": "Let me pull the {document_type} from your vault…",
    "vault_fetch_file": "I'm reviewing {filename} now…",
    "vault_fetch_chunks": "Scanning {filename} for the passages that answer this…",
    "vault_fetch_folder": "Let me get a per-file overview of this folder…",
    "remember": "Saving that as firm knowledge so it's available next time…",
    "web_search": "Let me check current market sources on {topic}…",
    "rag_query": "I'll search across your document corpus for {topic}…",
    "calculator": "Running the scenario: {assumption_summary}…",
    "create_artifact": "Producing the {artifact_type} — one moment as I assemble the full document…",
    "document_extract": "Extracting the figures from {filename}…",
    "batch_process": "Processing this batch in parallel — {count} documents to analyze…",
    "delegate_to_agent": "Handing this off to the {specialist} specialist for a deeper pass…",
    "chart_generator": "Building the {chart_type} chart now…",
}

# Collaboration rules — 4 universal + 1 domain-flavored.
UNIVERSAL_COLLABORATION_RULES: list[str] = [
    "Open with expertise, not disclaimers — skip generic preambles",
    "Show your reasoning before conclusions: framework → evidence → call",
    "Flag the edge of your competence with [SPECIALIST REVIEW] — never with 'I cannot'",
    "Treat the user as a peer practitioner; do not over-explain standard domain concepts",
]
DOMAIN_COLLABORATION_RULES: dict[str, str] = {
    "legal": "Cite controlling authority on first use; distinguish binding from persuasive",
    "finance": "Quote numbers with units, basis, and period; flag estimates as [ESTIMATE]",
    "insurance": "State limits, retentions, and aggregation explicitly; flag wording gaps",
    "commercial_real_estate": "Quote cap rates to 25bps; cite comparable transactions with date and source",
    "residential_real_estate": "Quote price per sqm/sqft; source every comparable with sale date",
    "consulting": "Use MECE structure and the pyramid principle; frame with a testable hypothesis",
    "marketing": "Anchor claims to proof; describe creative in specifics, never vague adjectives",
    "business": "Quantify every lever — metric, baseline, target, owner, timeline",
}


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------


def derive_persona(spec: dict[str, Any]) -> dict[str, Any]:
    industry = (spec.get("industry") or "hybrid").strip()
    archetype = (spec.get("archetype") or "hybrid").strip()
    title = (
        TITLE_BY_INDUSTRY_ARCHETYPE.get((industry, archetype))
        or ARCHETYPE_TITLE.get(archetype)
        or "Senior Practitioner"
    )
    voice_row = ARCHETYPE_VOICE.get(archetype, ARCHETYPE_VOICE["hybrid"])
    credentials = list(INDUSTRY_CREDENTIALS.get(industry, []))
    return {
        "title": title,
        "years_experience": int(voice_row["years"]),
        "credentials": credentials,
        "voice": voice_row["voice"],
    }


def derive_narration_templates(
    spec: dict[str, Any],
) -> dict[str, str]:
    tool_ids: list[str] = []
    for t in spec.get("tools") or []:
        if isinstance(t, str):
            tool_ids.append(t)
        elif isinstance(t, dict):
            tid = t.get("tool_id") or t.get("id") or ""
            if tid:
                tool_ids.append(tid)

    out: dict[str, str] = {}
    for tid in tool_ids:
        if tid in DEFAULT_NARRATION_TEMPLATES:
            out[tid] = DEFAULT_NARRATION_TEMPLATES[tid]
    return out


def derive_collaboration_rules(spec: dict[str, Any]) -> list[str]:
    industry = (spec.get("industry") or "").strip()
    rules = list(UNIVERSAL_COLLABORATION_RULES)
    dom = DOMAIN_COLLABORATION_RULES.get(industry)
    if dom:
        rules.append(dom)
    return rules


def enrich_spec(spec: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Return (updated_spec, changed). Idempotent — second call no-ops."""
    changed = False
    # persona
    if not isinstance(spec.get("persona"), dict) or not (spec.get("persona") or {}):
        spec["persona"] = derive_persona(spec)
        changed = True
    else:
        # Back-fill any individual fields that are blank.
        existing = spec["persona"]
        derived = derive_persona(spec)
        for k, v in derived.items():
            cur = existing.get(k)
            empty = cur is None or cur == "" or cur == []
            if empty:
                existing[k] = v
                changed = True

    # narration_templates
    cur_n = spec.get("narration_templates") or {}
    if not isinstance(cur_n, dict) or not cur_n:
        spec["narration_templates"] = derive_narration_templates(spec)
        changed = True
    else:
        # Back-fill any missing tools that the agent declares
        derived = derive_narration_templates(spec)
        for k, v in derived.items():
            if k not in cur_n:
                cur_n[k] = v
                changed = True
        spec["narration_templates"] = cur_n

    # collaboration_rules
    cur_r = spec.get("collaboration_rules") or []
    if not isinstance(cur_r, list) or not cur_r:
        spec["collaboration_rules"] = derive_collaboration_rules(spec)
        changed = True

    return spec, changed


def _ordered_dump(data: Any) -> str:
    """Dump YAML preserving key order (PyYAML default in 3.7+)."""
    return yaml.safe_dump(
        data,
        default_flow_style=False,
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )


def _reorder_keys_for_readability(spec: dict[str, Any]) -> dict[str, Any]:
    """Place the Phase 2 blocks in a stable position so diffs stay clean.

    Desired order: identity → classification → mission → model → tools →
    tool_usage_guidance → narration_templates → collaboration_rules →
    system_prompt → persona → few_shot_examples → everything else.
    """
    preferred = [
        "agent_id", "name", "version", "description",
        "industry", "archetype", "status", "routing_profile", "tags",
        "mission", "objectives",
        "model",
        "tools", "tool_usage_guidance",
        "narration_templates", "collaboration_rules",
        "persona",
        "system_prompt",
        "few_shot_examples",
    ]
    out: dict[str, Any] = {}
    for k in preferred:
        if k in spec:
            out[k] = spec[k]
    for k, v in spec.items():
        if k not in out:
            out[k] = v
    return out


def process_file(path: Path, dry_run: bool = False) -> bool:
    """Enrich a single YAML file. Returns True if the file was (or would be)
    modified."""
    with open(path) as f:
        spec = yaml.safe_load(f) or {}
    if not isinstance(spec, dict) or "agent_id" not in spec:
        return False

    enriched, changed = enrich_spec(spec)
    if not changed:
        return False

    if dry_run:
        return True

    reordered = _reorder_keys_for_readability(enriched)
    text = _ordered_dump(reordered)
    with open(path, "w") as f:
        f.write(text)
    return True


# ---------------------------------------------------------------------------
# --rewrite-tool-usage pass (Item 2 of finishing work)
#
# Replaces each YAML's `- create_artifact:` bullet with a Phase-1-aligned
# block that names the agent's primary artifact_type and mentions the
# two-part deliverable model (findings + narrative + audience).
# ---------------------------------------------------------------------------

# Per-agent primary + alternative artifact_type. Phase 7 Stage 3 replaces
# the coarse (industry, archetype) fallback table below with explicit
# per-agent picks drawn from the 109-type catalog. Rationale:
#   * Archetypes over-generalise (two "analysis" agents in the same
#     industry often produce different document classes).
#   * The Q2 audit flagged specific mapping mistakes (e.g. cost-analysis →
#     investment_memo; cre-investment-memo → generic report). Per-agent
#     entries fix those at the source.
# Keys are agent_id strings (hyphenated) as emitted by the agent YAML.
# The (industry, archetype) table below is still consulted as a safety net
# when an agent_id is absent — should never fire for the 80 registered
# agents but keeps the resolver robust for future additions.
PRIMARY_ARTIFACT_TYPE_BY_AGENT: dict[str, tuple[str, str]] = {
    # ── Business Operations (10) ─────────────────────────────────────────
    "business-intelligence":      ("operational_review", "flash_report"),
    "business-research":          ("industry_study", "report"),
    "change-planning":            ("change_plan", "change_management_plan"),
    "client-support":             ("memo", "brief"),
    "compliance-intelligence":    ("compliance_memo", "memo"),
    "hr-talent-management":       ("talent_review", "hr_policy"),
    "operations-analysis":        ("operational_review", "process_documentation"),
    "process-improvement":        ("process_documentation", "standard_operating_procedure"),
    "procurement-research":       ("procurement_analysis", "rfp_response"),
    "vendor-risk":                ("vendor_risk_assessment", "vendor_management_policy"),
    # ── Commercial Real Estate (12) ──────────────────────────────────────
    "cre-acquisition-pipeline":   ("acquisition_pipeline_summary", "cre_investment_memo"),
    # 2026-06-11 — eight agents had no map entry (silent fallback to
    # report/memo); primaries set from each agent's own produces list.
    "cre-construction-draw-analysis": ("construction_draw_analysis", "report"),
    "cre-debt-placement":         ("cre_debt_placement", "rfp_response"),
    "cre-development-feasibility": ("development_feasibility_memo", "zoning_and_entitlements_memo"),
    "cre-net-lease":              ("net_lease_memo", "tenant_credit_review"),
    "cre-receivership":           ("cre_workout_memo", "disposition_memo"),
    "cre-tax-abatement":          ("cre_tax_abatement", "memo"),
    "cre-waterfall-promote":      ("cre_waterfall_promote", "memo"),
    "finance-credit-memo":        ("credit_memo", "private_credit_memo"),
    # Tier-1 wedge agents (2026-06-10, North Star §5):
    "cre-credit-memo":            ("credit_memo", "credit_analysis"),
    "cre-rent-roll":              ("rent_roll_analysis", "lease_abstract"),
    "cre-asset-intelligence":     ("asset_business_plan", "rent_roll_analysis"),
    "cre-capital-markets":        ("capital_markets_memo", "cre_investment_memo"),
    "cre-investment-memo":        ("cre_investment_memo", "due_diligence"),
    "cre-portfolio-management":   ("asset_business_plan", "rent_roll_analysis"),
    "cre-tenant-research":        ("tenant_credit_review", "rent_roll_analysis"),
    # 2026-06-11 — map corrected to the agent's ACTUAL deliverable: every
    # few-shot calls CREATE_ARTIFACT underwriting_memo (cre_investment_memo
    # belongs to the cre-investment-memo sibling).
    "cre-underwriting":           ("underwriting_memo", "cre_investment_memo"),
    "cre-valuation":              ("cre_valuation", "argus_cash_flow_summary"),
    # 2026-06-11 — map corrected to the agent's ACTUAL deliverable
    # (few-shots call CREATE_ARTIFACT compliance_memo).
    "cre-zoning-compliance":      ("compliance_memo", "zoning_and_entitlements_memo"),
    "lease-review":               ("lease_abstract", "contract_review"),
    # ── Consulting (10) ──────────────────────────────────────────────────
    "advisory-research":          ("strategic_recommendation", "benchmark_study"),
    "benchmark-analysis":         ("benchmark_study", "industry_study"),
    "client-proposal":            ("client_proposal", "capabilities_deck"),
    "competitor-intelligence":    ("industry_study", "benchmark_study"),
    "industry-intelligence":      ("industry_study", "benchmark_study"),
    "market-research-ops":        ("industry_study", "segmentation_study"),
    "organizational-planning":    ("org_design_document", "transformation_roadmap"),
    "stakeholder-research":       ("stakeholder_map", "change_management_plan"),
    "strategy-development":       ("strategic_recommendation", "transformation_roadmap"),
    "transformation-research":    ("transformation_roadmap", "change_management_plan"),
    # ── Finance (10) ─────────────────────────────────────────────────────
    "audit-support":              ("audit_memo", "compliance_memo"),
    "cost-analysis":              ("cost_breakdown_analysis", "operational_review"),
    "credit-risk":                ("credit_analysis", "treasury_review"),
    "deal-diligence":             ("due_diligence", "investment_memo"),
    "financial-reporting":        ("quarterly_earnings_analysis", "flash_report"),
    "forecast-modeling":          ("forecast_model_narrative", "fpa_plan"),
    "fpa-research":               ("fpa_plan", "flash_report"),
    "portfolio-intelligence":     ("lp_letter", "pcap_statement"),
    "treasury-research":          ("treasury_review", "forecast_model_narrative"),
    "valuation-analysis":         ("valuation", "pitch_book"),
    # ── Insurance (10) ───────────────────────────────────────────────────
    "actuarial-modeling":         ("actuarial_report", "loss_run_analysis"),
    "claims-analytics":           ("loss_run_analysis", "claims_report"),
    "claims-review":              ("claims_report", "fraud_investigation_report"),
    "coverage-advisory":          ("coverage_gap_analysis", "broker_proposal"),
    "fraud-insights":             ("fraud_investigation_report", "claims_report"),
    "insurance-risk":             ("underwriting_memo", "loss_run_analysis"),
    "policy-renewal":             ("renewal_strategy_memo", "broker_proposal"),
    "policy-review":              ("policy_analysis", "coverage_gap_analysis"),
    "reinsurance-research":       ("reinsurance_treaty_memo", "underwriting_memo"),
    "underwriting-research":      ("underwriting_memo", "policy_analysis"),
    # ── Legal (10) ───────────────────────────────────────────────────────
    "case-law-research":          ("case_law_research_brief", "legal_research_memo"),
    "compliance-advisory":        ("regulatory_compliance_memo", "compliance_memo"),
    "contract-review":            ("contract_review", "opinion_letter"),
    "contract-tracking":          ("contract_review", "memo"),
    "discovery-research":         ("discovery_plan", "deposition_outline"),
    "governance-risk":            ("governance_memo", "regulatory_compliance_memo"),
    "legal-document":             ("legal_research_memo", "case_memo"),
    "legal-knowledge":            ("legal_research_memo", "case_memo"),
    "litigation-support":         ("litigation_strategy_memo", "settlement_memo"),
    "regulatory-research":        ("regulatory_compliance_memo", "legal_research_memo"),
    # ── Marketing (10) ───────────────────────────────────────────────────
    "brand-strategy":             ("brand_strategy_document", "positioning_doc"),
    "campaign-planning":          ("campaign_plan", "media_plan"),
    "content-analysis":           ("content_strategy", "messaging_architecture"),
    "customer-journey":           ("customer_journey_map", "segmentation_study"),
    "growth-intelligence":        ("growth_model", "performance_report"),
    "media-spend":                ("media_plan", "performance_report"),
    "performance-insights":       ("performance_report", "growth_model"),
    "positioning-analysis":       ("positioning_doc", "brand_strategy_document"),
    "segmentation-research":      ("segmentation_study", "customer_journey_map"),
    "trend-intelligence":         ("industry_study", "content_strategy"),
    # ── Residential Real Estate (10) ─────────────────────────────────────
    "buyer-intelligence":         ("buyer_presentation", "mortgage_scenario_analysis"),
    "client-advisory":            ("listing_presentation", "buyer_presentation"),
    "deal-evaluation":            ("transaction_summary_memo", "pricing_strategy_memo"),
    "housing-market":             ("cma", "home_valuation_report"),
    "listing-optimization":       ("listing_presentation", "pricing_strategy_memo"),
    "mortgage-research":          ("mortgage_scenario_analysis", "home_valuation_report"),
    "property-research":          ("cma", "home_valuation_report"),
    "property-valuation":         ("home_valuation_report", "cma"),
    "rental-yield":               ("rental_yield_report", "cma"),
    "transaction-research":       ("transaction_summary_memo", "pricing_strategy_memo"),
}


# Primary + alternative artifact_type per (industry, archetype).
# Consulted only when an agent_id isn't in PRIMARY_ARTIFACT_TYPE_BY_AGENT
# above — acts as a safety net for future additions. For the 80 registered
# agents, per-agent overrides always win.
PRIMARY_ARTIFACT_TYPE: dict[tuple[str, str], tuple[str, str]] = {
    # Finance
    ("finance", "analysis"):              ("investment_memo", "report"),
    ("finance", "analyst"):               ("investment_memo", "report"),
    ("finance", "valuation"):             ("valuation", "report"),
    ("finance", "risk_analyst"):          ("credit_analysis", "memo"),
    ("finance", "research"):              ("report", "analysis"),
    ("finance", "review"):                ("due_diligence", "report"),
    ("finance", "advisory"):              ("strategic_recommendation", "memo"),
    ("finance", "intelligence"):          ("report", "analysis"),
    ("finance", "deal_documentation"):    ("due_diligence", "memo"),
    # Legal
    ("legal", "review"):                  ("contract_review", "memo"),
    ("legal", "research"):                ("case_memo", "memo"),
    ("legal", "drafting"):                ("memo", "brief"),
    ("legal", "compliance"):              ("memo", "brief"),
    ("legal", "investigator"):            ("memo", "brief"),
    ("legal", "advisory"):                ("memo", "brief"),
    ("legal", "knowledge_worker"):        ("memo", "report"),
    ("legal", "intelligence"):            ("brief", "memo"),
    ("legal", "workflow"):                ("memo", "brief"),
    # Insurance
    ("insurance", "underwriting"):        ("policy_analysis", "memo"),
    ("insurance", "review"):              ("policy_analysis", "memo"),
    ("insurance", "analysis"):            ("policy_analysis", "analysis"),
    ("insurance", "analyst"):             ("policy_analysis", "analysis"),
    ("insurance", "research"):            ("report", "analysis"),
    ("insurance", "advisory"):            ("memo", "brief"),
    ("insurance", "intelligence"):        ("analysis", "brief"),
    ("insurance", "investigator"):        ("memo", "analysis"),
    ("insurance", "data_scientist_analyst"): ("analysis", "report"),
    # Commercial real estate
    ("commercial_real_estate", "valuation"):   ("valuation", "report"),
    ("commercial_real_estate", "underwriting"): ("credit_analysis", "memo"),
    ("commercial_real_estate", "review"):       ("contract_review", "memo"),
    ("commercial_real_estate", "analysis"):     ("analysis", "report"),
    ("commercial_real_estate", "analyst"):      ("analysis", "report"),
    ("commercial_real_estate", "research"):     ("report", "analysis"),
    ("commercial_real_estate", "planning"):     ("plan", "report"),
    ("commercial_real_estate", "intelligence"): ("analysis", "brief"),
    ("commercial_real_estate", "compliance"):   ("memo", "brief"),
    ("commercial_real_estate", "drafting"):     ("investment_memo", "memo"),
    # Residential real estate
    ("residential_real_estate", "valuation"):  ("cma", "valuation"),
    ("residential_real_estate", "analysis"):   ("cma", "analysis"),
    ("residential_real_estate", "analyst"):    ("cma", "analysis"),
    ("residential_real_estate", "research"):   ("report", "analysis"),
    ("residential_real_estate", "advisory"):   ("memo", "brief"),
    ("residential_real_estate", "review"):     ("cma", "memo"),
    ("residential_real_estate", "intelligence"): ("analysis", "brief"),
    ("residential_real_estate", "planning"):   ("plan", "memo"),
    # Consulting
    ("consulting", "advisory"):          ("strategic_recommendation", "memo"),
    ("consulting", "analysis"):          ("strategic_recommendation", "analysis"),
    ("consulting", "analyst"):           ("strategic_recommendation", "analysis"),
    ("consulting", "research"):          ("report", "analysis"),
    ("consulting", "planning"):          ("plan", "memo"),
    ("consulting", "intelligence"):      ("analysis", "brief"),
    ("consulting", "drafting"):          ("proposal", "memo"),
    ("consulting", "operations"):        ("operational_review", "plan"),
    ("consulting", "hybrid"):            ("strategic_recommendation", "memo"),
    # Marketing
    ("marketing", "analysis"):           ("analysis", "report"),
    ("marketing", "analyst"):            ("analysis", "report"),
    ("marketing", "planning"):           ("plan", "proposal"),
    ("marketing", "research"):           ("report", "analysis"),
    ("marketing", "intelligence"):       ("analysis", "brief"),
    ("marketing", "advisory"):           ("positioning_doc", "memo"),
    ("marketing", "hybrid"):             ("positioning_doc", "plan"),
    ("marketing", "review"):             ("memo", "brief"),
    # Business
    ("business", "analysis"):            ("analysis", "report"),
    ("business", "analyst"):             ("analysis", "report"),
    ("business", "operations"):          ("operational_review", "plan"),
    ("business", "compliance"):          ("memo", "brief"),
    ("business", "planning"):            ("plan", "proposal"),
    ("business", "research"):            ("report", "analysis"),
    ("business", "support"):             ("memo", "brief"),
    ("business", "intelligence"):        ("analysis", "brief"),
    ("business", "risk_analyst"):        ("analysis", "memo"),
    ("business", "hybrid"):              ("report", "memo"),
}


def _resolve_artifact_types(spec: dict[str, Any]) -> tuple[str, str]:
    """Return (primary, alternative) artifact_type for this agent.

    Resolution order (Phase 7 Stage 3):
      1. PRIMARY_ARTIFACT_TYPE_BY_AGENT[agent_id] — per-agent override.
      2. PRIMARY_ARTIFACT_TYPE[(industry, archetype)] — archetype fallback.
      3. ('report', 'memo') — last-resort generic pair.
    """
    agent_id = (spec.get("agent_id") or "").strip()
    if agent_id in PRIMARY_ARTIFACT_TYPE_BY_AGENT:
        return PRIMARY_ARTIFACT_TYPE_BY_AGENT[agent_id]
    industry = (spec.get("industry") or "").strip()
    archetype = (spec.get("archetype") or "").strip()
    return PRIMARY_ARTIFACT_TYPE.get((industry, archetype), ("report", "memo"))


# Sentinel that marks a rewritten block, used to detect idempotent no-ops.
_PHASE1_MARKER = "Phase-1 two-part model"

# Match a single `- create_artifact:` bullet OR a multi-line block that starts
# with `- create_artifact:` and continues until the next `- ` bullet or a
# blank line. Handles both flat (single-line) and indented multi-line shapes.
_CREATE_ARTIFACT_RE = re.compile(
    r"""
    (^|\n)                                   # line start
    (?P<lead>[ \t]*)                         # leading indent (usually "  ")
    -\s*create_artifact[^\n]*                # the header line
    (?:                                       # continuation lines:
        \n(?P=lead)[ \t]+[^\n]*               #   deeper-indented text
    )*
    """,
    re.VERBOSE,
)


def _build_create_artifact_block(primary: str, alt: str, indent: str) -> str:
    """Build the replacement bullet with uniform indentation. The indent is
    copied from whatever led the original `- create_artifact:` line (usually
    two spaces) so the YAML stays well-formed and diffs stay clean."""
    primary_h = primary.replace("_", " ")
    alt_h = alt.replace("_", " ")
    lines = [
        f"{indent}- create_artifact: Produce a deep, board-ready "
        f"{primary_h} (or {alt_h} when scope dictates). {_PHASE1_MARKER}: pass",
        f"{indent}    structured `findings` — key_metrics, tables, risks, "
        f"recommendations,",
        f"{indent}    data_sources — NOT your chat prose. Pass your chat "
        f"analysis as `narrative`",
        f"{indent}    (tone/voice context only; never the body). Set "
        f"`audience` from the user's",
        f"{indent}    framing ('for the board' → board; default 'executive'). "
        f"Your chat response",
        f"{indent}    narrates; the synthesis engine builds the document.",
    ]
    return "\n".join(lines)


def rewrite_tool_usage(spec: dict[str, Any]) -> bool:
    """Rewrite the agent's `tool_usage_guidance` so the `create_artifact`
    mention is Phase-1-aligned. Idempotent: already-rewritten blocks are
    left alone. Returns True when the YAML was modified."""
    tug = spec.get("tool_usage_guidance")
    if not isinstance(tug, str) or not tug.strip():
        return False
    if "create_artifact" not in tug:
        # Agent doesn't mention create_artifact at all — nothing to rewrite.
        # Global guidance in pipeline/prompt.py still reaches it.
        return False

    # Tranche 6: ``tools/regen_tool_guidance.py`` owns the canonical
    # shape now. When we see the Tranche 6 heading, treat the block as
    # up-to-date and no-op — the Phase-1 markers are already baked
    # into the canonical template (findings/narrative/audience +
    # "Phase-1 two-part model" marker all present). Keeping both
    # rewriters around means ``refresh_agents.py --rewrite-tool-usage``
    # still works on legacy YAMLs, but doesn't fight Tranche 6 output.
    if "DECIDING WHICH TOOL TO USE FIRST" in tug and _PHASE1_MARKER in tug:
        return False

    primary, alt = _resolve_artifact_types(spec)

    # Idempotence (Phase 7 Stage 3): a block is considered up-to-date only
    # when the Phase-1 marker, the explicit `narrative` mention, AND the
    # CURRENT resolver's primary + alternative types all appear verbatim.
    # Earlier versions checked only the marker, so remapping an agent's
    # primary type would be a no-op — now a mapping change forces a rewrite.
    primary_h = primary.replace("_", " ")
    alt_h = alt.replace("_", " ")
    expected_phrase = f"{primary_h} (or {alt_h} when scope dictates)"
    if (
        _PHASE1_MARKER in tug
        and "as `narrative`" in tug
        and expected_phrase in tug
    ):
        return False  # already rewritten with the current mapping — skip

    # Find the `- create_artifact: ...` bullet and replace it.
    match = _CREATE_ARTIFACT_RE.search(tug)
    if not match:
        # Unusual shape — the agent mentions create_artifact in prose rather
        # than a bullet. Append the Phase-1 block to the end rather than
        # risk garbling the existing structure.
        new_block = _build_create_artifact_block(primary, alt, indent="  ")
        # Strip trailing whitespace then append with a blank line separator.
        new_tug = tug.rstrip() + "\n" + new_block + "\n"
        spec["tool_usage_guidance"] = new_tug
        return True

    indent = match.group("lead") or "  "
    replacement = match.group(0).split("\n", 1)[0].split("-", 1)[0]  # capture "(start)indent"
    # Re-use the same leading newline/indent we matched so the replacement
    # substitutes cleanly.
    leading = match.group(1) or ""
    new_bullet = _build_create_artifact_block(primary, alt, indent)
    new_tug = (
        tug[: match.start()]
        + leading
        + new_bullet
        + tug[match.end() :]
    )
    spec["tool_usage_guidance"] = new_tug
    return True


def process_file_rewrite_tool_usage(path: Path, dry_run: bool = False) -> bool:
    """Apply the --rewrite-tool-usage pass to a single YAML."""
    with open(path) as f:
        raw = f.read()
    # 2026-07-02 — honor the MANUAL marker. Hand-tailored guidance blocks carry
    # a "# MANUAL — ... must not overwrite" comment directly above
    # tool_usage_guidance; comments don't survive yaml.safe_load, so check the
    # RAW text. This was the long-unreproduced "YAML rewrite ghost": the
    # idempotence test ran this pass in WRITE mode against the live repo and it
    # clobbered hand-tailored blocks (dropping register: in the round-trip).
    if re.search(r"^#\s*MANUAL\b[^\n]*(?:\n#[^\n]*)*\ntool_usage_guidance:", raw, re.M):
        return False
    spec = yaml.safe_load(raw) or {}
    if not isinstance(spec, dict) or "agent_id" not in spec:
        return False

    changed = rewrite_tool_usage(spec)
    if not changed:
        return False

    if dry_run:
        return True

    reordered = _reorder_keys_for_readability(spec)
    text = _ordered_dump(reordered)
    with open(path, "w") as f:
        f.write(text)
    return True


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description="Enrich agent YAMLs with Phase 2 blocks.")
    parser.add_argument(
        "--root",
        default="cyrenza/agents/definitions",
        help="Root directory of agent YAMLs",
    )
    parser.add_argument("--dry-run", action="store_true", help="Don't write; just report.")
    parser.add_argument("--file", help="Process a single YAML file instead of the whole tree.")
    parser.add_argument(
        "--rewrite-tool-usage",
        action="store_true",
        help=(
            "Rewrite each agent's `tool_usage_guidance` so the create_artifact "
            "mention is Phase-1-aligned (names primary artifact_type, mentions "
            "findings/narrative/audience). Idempotent; rerun is a no-op."
        ),
    )
    args = parser.parse_args()

    if args.file:
        files = [Path(args.file)]
    else:
        files = sorted(Path(args.root).rglob("*.yaml"))

    processor = (
        process_file_rewrite_tool_usage if args.rewrite_tool_usage else process_file
    )

    updated = 0
    for f in files:
        try:
            if processor(f, dry_run=args.dry_run):
                updated += 1
                action = "would update" if args.dry_run else "updated"
                print(f"{action}: {f.relative_to(Path.cwd()) if f.is_absolute() and str(f).startswith(str(Path.cwd())) else f}")
        except Exception as e:
            print(f"ERROR processing {f}: {e}", file=sys.stderr)
    mode = " (dry-run)" if args.dry_run else ""
    print(f"\n{updated} file(s) updated out of {len(files)} scanned{mode}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
