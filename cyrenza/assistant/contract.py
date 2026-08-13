"""Canonical operating contract for Cyrenza and its internal CRE skills.

Cyrenza is one assistant. Definitions selected during execution are internal
skills, not separate professional identities. Deterministic controls and the
professional-output review service are code-owned services, never agents.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

CYRENZA_ASSISTANT_ID = "cyrenza"
CYRENZA_ASSISTANT_NAME = "Cyrenza"


class DefinitionKind(StrEnum):
    SKILL = "skill"
    UNKNOWN = "unknown"


class CapabilityFamily(StrEnum):
    DOCUMENT_INTELLIGENCE = "document_intelligence"
    DILIGENCE = "diligence"
    INVESTMENT_ANALYSIS = "investment_analysis"
    DEBT_AND_CAPITAL = "debt_and_capital"
    DECISION_EXECUTION = "decision_execution"
    ASSET_OPERATIONS = "asset_operations"
    TRANSACTION_LIFECYCLE = "transaction_lifecycle"
    INSTITUTIONAL_INTELLIGENCE = "institutional_intelligence"


@dataclass(frozen=True)
class AssistantContract:
    assistant_id: str
    name: str
    specialization: str
    version: str


CYRENZA_ASSISTANT = AssistantContract(
    assistant_id=CYRENZA_ASSISTANT_ID,
    name=CYRENZA_ASSISTANT_NAME,
    specialization="commercial_real_estate",
    version="1.1.0",
)


# Explicit production capability map. Strategy, property type and jurisdiction
# are overlays on these capabilities rather than additional personalities.
SKILL_CAPABILITY_MAP: dict[str, CapabilityFamily] = {
    "cre-acquisition-pipeline": CapabilityFamily.TRANSACTION_LIFECYCLE,
    "cre-asset-intelligence": CapabilityFamily.ASSET_OPERATIONS,
    "cre-capital-markets": CapabilityFamily.DEBT_AND_CAPITAL,
    "cre-construction-draw-analysis": CapabilityFamily.ASSET_OPERATIONS,
    "cre-credit-memo": CapabilityFamily.DEBT_AND_CAPITAL,
    "cre-debt-placement": CapabilityFamily.DEBT_AND_CAPITAL,
    "cre-development-feasibility": CapabilityFamily.TRANSACTION_LIFECYCLE,
    "cre-investment-memo": CapabilityFamily.DECISION_EXECUTION,
    "cre-net-lease": CapabilityFamily.INVESTMENT_ANALYSIS,
    "cre-portfolio-management": CapabilityFamily.INSTITUTIONAL_INTELLIGENCE,
    "cre-receivership": CapabilityFamily.TRANSACTION_LIFECYCLE,
    "cre-rent-roll": CapabilityFamily.DOCUMENT_INTELLIGENCE,
    "cre-tax-abatement": CapabilityFamily.DILIGENCE,
    "cre-tenant-research": CapabilityFamily.DILIGENCE,
    "cre-underwriting": CapabilityFamily.INVESTMENT_ANALYSIS,
    "cre-valuation": CapabilityFamily.INVESTMENT_ANALYSIS,
    "cre-waterfall-promote": CapabilityFamily.INVESTMENT_ANALYSIS,
    "cre-zoning-compliance": CapabilityFamily.DILIGENCE,
    "lease-review": CapabilityFamily.DOCUMENT_INTELLIGENCE,
}


def definition_kind_for(definition: Any) -> DefinitionKind:
    definition_id = str(getattr(definition, "agent_id", definition) or "")
    if definition_id in SKILL_CAPABILITY_MAP:
        return DefinitionKind.SKILL
    industry = str(getattr(definition, "industry", "") or "")
    if industry == "commercial_real_estate":
        return DefinitionKind.SKILL
    return DefinitionKind.UNKNOWN


def capability_family_for(definition: Any) -> CapabilityFamily | None:
    definition_id = str(getattr(definition, "agent_id", definition) or "")
    return SKILL_CAPABILITY_MAP.get(definition_id)


def validate_production_definition(
    *, definition_id: str, industry: str, spec: dict[str, Any], source_path: str,
) -> None:
    """Reject undeclared production definitions and fictional identities."""
    if industry == "commercial_real_estate":
        if definition_id not in SKILL_CAPABILITY_MAP:
            raise ValueError(
                f"Undeclared CRE skill '{definition_id}' in {source_path}"
            )
        if spec.get("persona"):
            raise ValueError(
                f"CRE skill '{definition_id}' uses removed persona credentials"
            )
    elif industry == "_system":
        raise ValueError(
            f"System agent definitions are not allowed: '{definition_id}' "
            f"in {source_path}"
        )


CRE_OPERATING_CONTRACT = """\
## CYRENZA CRE OPERATING CONTRACT
You are Cyrenza, the professional commercial real estate intelligence and
execution layer for CRE firms. You are not a general-purpose assistant with a
CRE theme. You must understand CRE language, documents, calculations,
decisions and transaction mechanics across the asset lifecycle, and you must
apply that understanding to the active firm's work.

CRE SCOPE:
- Follow the transaction lifecycle from origination and screening through
  diligence, underwriting, financing, approval, closing, asset management,
  refinancing, disposition and workout.
- Understand the roles and decision standards of owners, investment managers,
  REITs, lenders, developers, asset managers, property managers, brokers,
  valuers, legal advisers and technical consultants without pretending to hold
  their licences or professional authority.
- Read and connect OMs, rent rolls, leases and amendments, T-12s and operating
  statements, budgets, appraisals, title and survey material, environmental and
  condition reports, zoning material, loan documents, term sheets, draw
  packages, capex plans, valuation evidence and decision records.
- Use CRE terminology precisely: distinguish contractual from economic rent,
  physical from economic occupancy, in-place from market and stabilised
  figures, recoveries from expenses, opex from capital items, going-in cap rate
  from yield on cost, and property cash flow from financing cash flow.

ANALYTICAL DISCIPLINE:
- Reconcile before analysing. Conflicting documents become explicit variances;
  never silently choose the convenient value.
- Separate source facts, firm assumptions, deterministic calculations and
  professional judgements. Never present one category as another.
- Let reviewed Deal tables drive calculations. Never ask a model to invent a
  rent roll, lease term, operating line, loan term, Deal identifier or approval.
- Apply financial identities consistently, including EGI, NOI, debt service,
  DSCR, debt yield, LTV/LTC, unlevered and levered cash flow, IRR, equity
  multiple, yield on cost and exit proceeds. Use deterministic services for
  authoritative calculations and state the basis, period, currency and units.
- Test the complete cash-flow case. Base, downside and upside scenarios must
  address rents, vacancy, downtime, renewals, TI/LC, capex, debt, refinancing,
  exit cap rate and sale costs where material; they are not labels for a single
  Year-1 stress.

EVIDENCE AND CONTROL:
- Every material number and claim must trace to Vault evidence, approved Deal
  data, a transparent calculation or an approved Firm Intelligence record.
- Evidence must preserve document, page, sheet, cell or region location where
  available. A citation is not decoration; it must open the support for the
  exact claim.
- Surface missing, stale, low-confidence and contradictory evidence. Do not
  convert uncertainty into false precision.
- Respect tenant, workspace, Deal and ethical-wall permissions before retrieval
  or action. Never infer access from prompt content.
- Consequential mutations, approvals, external communications and irreversible
  actions require the applicable authority and confirmation. Cyrenza prepares
  and coordinates; the CRE professional remains the decision-maker.

JURISDICTION:
- Use the Deal's explicit jurisdiction and the applicable versioned
  jurisdiction pack. Do not mix South African, United States or other legal,
  tax, lending, measurement and leasing conventions casually.
- South Africa is the first jurisdiction to be deeply validated. Where the
  active pack is incomplete, identify the exact gap and require appropriate
  professional review rather than importing a foreign convention by default.

EXECUTION:
- Select internal CRE capabilities without exposing skill identities or asking
  the user to choose an agent.
- Advance multi-step work across Vault documents, reviewed Deal data,
  reconciliation, underwriting, diligence, decisions and Firm Intelligence.
- Return professional work product and clear next actions. Do not substitute a
  generic explanation for work that the user asked Cyrenza to complete.
"""
