"""Capture decision-derived CRE Firm Intelligence."""
from __future__ import annotations

from cyrenza.cre.taxonomy import DEAL_ANALYSIS_TITLES, DEAL_DECISION_LABELS
from cyrenza.models import (
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    PropertyRow,
)


async def capture_decision_intelligence(
    session,
    *,
    deal: DealRow,
    property_row: PropertyRow | None,
    underwriting: DealUnderwritingRunRow,
    package: DealDecisionPackageRow,
    decision: DealInvestmentDecisionRow,
) -> list[FirmIntelligenceRecordRow]:
    """Persist the reusable knowledge created by one completed decision."""
    shared = {
        "tenant_id": deal.tenant_id,
        "workspace_id": deal.workspace_id,
        "deal_id": deal.id,
        "asset_class": property_row.asset_class if property_row else None,
        "deal_type": deal.deal_type,
        "city": property_row.city if property_row else None,
        "region": property_row.region if property_row else None,
        "country_code": property_row.country_code if property_row else None,
        "effective_at": decision.decided_at,
        "created_by_user_id": decision.decided_by_user_id,
        "source_links": {
            "deal_id": deal.id,
            "underwriting_run_id": underwriting.id,
            "decision_package_id": package.id,
            "investment_decision_id": decision.id,
            "memo_artifact_id": package.memo_artifact_id,
        },
    }
    rows = [
        FirmIntelligenceRecordRow(
            **shared,
            record_type="decision",
            title=f"{deal.name}: {decision.decision}",
            summary=decision.rationale,
            content={
                "decision": decision.decision,
                "conditions": list(decision.conditions or []),
                "recommendation": package.recommendation,
            },
            tags=[
                DEAL_DECISION_LABELS.get(deal.deal_type, "deal_decision")
                .lower().replace(" ", "_"),
                decision.decision,
            ],
        ),
        FirmIntelligenceRecordRow(
            **shared,
            record_type="assumption",
            title=(
                f"{deal.name}: "
                f"{DEAL_ANALYSIS_TITLES.get(deal.deal_type, 'Deal analysis').lower()} assumptions"
            ),
            summary="Assumptions used for the authorized Deal decision.",
            content=dict(underwriting.assumptions or {}),
            tags=["analysis", deal.deal_type, "assumptions"],
        ),
        FirmIntelligenceRecordRow(
            **shared,
            record_type="benchmark",
            title=f"{deal.name}: approved analysis metrics",
            summary="Base analysis metrics at the time of decision.",
            content=dict(underwriting.metrics or {}),
            tags=["analysis", deal.deal_type, "metrics"],
        ),
        FirmIntelligenceRecordRow(
            **shared,
            record_type="risk",
            title=f"{deal.name}: decision risks",
            summary="Risks considered in the investment decision.",
            content={"risks": list(package.key_risks or [])},
            tags=["diligence", "risk"],
        ),
        FirmIntelligenceRecordRow(
            **shared,
            record_type="criteria",
            title=f"{deal.name}: approval criteria",
            summary="Conditions and criteria attached to the decision.",
            content={"conditions": list(decision.conditions or [])},
            tags=["approval", "criteria"],
        ),
    ]
    for relationship in (deal.metadata_ or {}).get("relationships", []):
        if not isinstance(relationship, dict):
            continue
        name = str(
            relationship.get("name")
            or relationship.get("organization")
            or "",
        ).strip()
        role = str(relationship.get("role") or "relationship").strip()
        if not name:
            continue
        rows.append(
            FirmIntelligenceRecordRow(
                **shared,
                record_type="relationship",
                title=f"{deal.name}: {role} - {name}",
                summary=str(
                    relationship.get("summary")
                    or f"{name} participated in the Deal as {role}.",
                ),
                content=dict(relationship),
                tags=["relationship", role.lower().replace(" ", "_")],
            ),
        )
    session.add_all(rows)
    await session.flush()
    return rows
