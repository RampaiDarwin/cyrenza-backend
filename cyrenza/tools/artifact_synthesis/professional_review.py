"""Single automated professional-output evaluation contract for CRE artifacts.

This evaluator checks presentation, coherence and visible support. It does not
replace the deterministic services that own extraction, evidence resolution,
financial calculations, Deal readiness or approvals.

It is a system control, not work performed by Cyrenza's internal CRE experts
and not a substitute for the customer's professional review and authority.
"""

from __future__ import annotations

PROFESSIONAL_REVIEW_SERVICE_ID = "cre-professional-output-review"

# These boundaries are part of the production contract. They prevent an LLM
# review verdict from being mistaken for an authoritative business control.
AUTHORITATIVE_CONTROL_OWNERS: dict[str, str] = {
    "extraction_quality": "Vault document-intelligence pipeline",
    "evidence_resolution": "artifact provenance and citation services",
    "financial_model": "cyrenza.cre deterministic financial services",
    "deal_readiness": "CRE underwriting and decision-package services",
    "professional_output": PROFESSIONAL_REVIEW_SERVICE_ID,
}

_UNDERWRITING_TYPES = frozenset({
    "cre_investment_memo",
    "cre_valuation",
    "valuation",
    "underwriting_memo",
    "development_feasibility_memo",
    "offering_memorandum",
})
_DEBT_TYPES = frozenset({
    "credit_analysis",
    "credit_memo",
    "cre_credit_memo",
    "cre_debt_placement",
    "cre_workout_memo",
    "construction_draw_analysis",
})
_ASSET_TYPES = frozenset({
    "lease_abstract",
    "rent_roll_analysis",
    "asset_management_report",
    "asset_business_plan",
    "cam_reconciliation_narrative",
    "property_management_report",
})
_DILIGENCE_TYPES = frozenset({
    "due_diligence",
    "due_diligence_report",
    "diligence_issue_register",
    "estoppel_certificate_review",
    "cre_legal_transaction_memo",
    "zoning_report",
    "property_condition_report",
    "environmental_report",
})

_COMMON_RUBRIC = """\
- The deliverable answers its stated CRE purpose and is suitable for its audience.
- Material conclusions are specific, internally consistent and tied to visible
  evidence, approved Deal data, assumptions or transparent calculations.
- Facts, assumptions, calculations and professional judgement are not blurred.
- Missing, conflicting, stale or uncertain information is stated explicitly.
- Terminology, currency, units, dates, periods and jurisdiction are consistent.
- Recommendations identify the decision, principal drivers, material risks and
  conditions. Do not reward confidence unsupported by evidence.
"""

_RUBRICS: dict[str, str] = {
    "underwriting": """\
- Check that the valuation basis, NOI basis, scenario assumptions, capital costs,
  financing assumptions and exit assumptions are explained and coherent.
- Check that going-in, stabilised and exit measures are not conflated.
- Check that risks, sensitivities and decision conditions follow from the case
  presented. Do not independently certify formulas or recalculate the model.
""",
    "debt": """\
- Check that leverage and coverage measures identify their NOI, value, loan and
  debt-service bases and distinguish as-is from stabilised cases.
- Check that structure, covenants, reserves, recourse, cash management, hedging
  and intercreditor matters are addressed when material to the transaction.
- Check that the recommendation matches the described credit risks and terms.
""",
    "asset_operations": """\
- Check that lease terms, occupancy, rollover, recoveries, operating performance,
  leasing costs and capital work are presented without changing their source basis.
- Check that physical and economic measures, opex and capital items, and in-place
  and market assumptions remain distinct.
- Check that actions identify owner, timing, dependency and expected impact.
""",
    "diligence": """\
- Check that each material issue identifies the conflicting or missing evidence,
  potential impact, severity, owner, required resolution and current status.
- Check that unresolved matters are not presented as resolved and accepted risks
  are distinguished from corrected source data.
- Check that legal, tax, technical or regulatory conclusions respect professional
  limits and the active jurisdiction.
""",
    "decision": """\
- Check that the proposed decision follows from reviewed Deal data and clearly
  states risks, mitigants, approval conditions and unresolved exceptions.
- Check that the document distinguishes the recommendation from the recorded
  approval authority and does not imply approval that has not occurred.
""",
}


def rubric_name_for(artifact_type: str) -> str:
    """Return the narrow CRE rubric applicable to an artifact type."""
    normalized = (artifact_type or "").strip().lower()
    if normalized in _UNDERWRITING_TYPES:
        return "underwriting"
    if normalized in _DEBT_TYPES:
        return "debt"
    if normalized in _ASSET_TYPES:
        return "asset_operations"
    if normalized in _DILIGENCE_TYPES:
        return "diligence"
    return "decision"


def build_professional_review_prompt(artifact_type: str) -> str:
    """Build one concise CRE review prompt from the applicable rubric."""
    rubric_name = rubric_name_for(artifact_type)
    rubric = _RUBRICS[rubric_name]
    return f"""\
You are Cyrenza's automated professional-output evaluator for commercial real
estate. You are not a human reviewer, an internal CRE expert, another assistant
or a professional persona. Evaluate the finished artifact only for
professional-output quality, visible support and internal coherence.

CONTROL BOUNDARY:
- Do not claim to validate source existence, extraction accuracy, spreadsheet
  formulas, underwriting calculations, Deal readiness or approval authority.
- Those controls are enforced by deterministic domain services. You may flag an
  apparent inconsistency visible in the supplied artifact and source summary.
- Do not imply that a Cyrenza employee reviewed, approved or stands behind this
  individual assignment. Customer professionals retain review and authority.
- Do not invent missing source material, market standards, legal requirements,
  numerical thresholds or firm policy.

COMMON CRE REVIEW:
{_COMMON_RUBRIC}
ARTIFACT RUBRIC ({rubric_name}):
{rubric}
SEVERITY:
- blocking: the artifact's visible content is unsafe to present without repair.
- major: a material, actionable professional-output defect requiring revision.
- minor: a local drafting or presentation issue that does not alter the decision.

Every blocking or major issue must identify a concrete section, table, paragraph
or quoted claim and explain the visible contradiction or omission. Return at
most 10 issues. Do not manufacture issues.

Return only a fenced JSON object with this shape:
```json
{{
  "passed": true,
  "issues": [
    {{
      "severity": "minor",
      "location": "Section or table",
      "description": "Specific visible issue",
      "suggested_fix": "Concrete revision",
      "code": "optional_stable_code"
    }}
  ],
  "conviction_score": 8,
  "specificity_score": 8
}}
```
`passed` is true only when there are no blocking or major issues.
"""
