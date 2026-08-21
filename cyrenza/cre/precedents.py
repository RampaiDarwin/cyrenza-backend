"""Structured CRE underwriting precedent capture and comparison."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from cyrenza.models import (
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    PropertyRow,
)


async def create_underwriting_precedent(
    session,
    *,
    deal: DealRow,
    package: DealDecisionPackageRow,
    decision: DealInvestmentDecisionRow,
) -> DealUnderwritingPrecedentRow:
    """Snapshot the exact inputs, outputs, and decision used as a precedent."""
    run = await session.get(DealUnderwritingRunRow, package.underwriting_run_id)
    if run is None or run.status != "completed":
        raise ValueError("A completed underwriting run is required for precedent capture")
    scenarios = list((await session.scalars(
        select(DealUnderwritingScenarioRow).where(
            DealUnderwritingScenarioRow.underwriting_run_id == run.id,
        )
    )).all())
    scenario_by_name = {row.scenario_name: row for row in scenarios}
    if not scenario_by_name:
        raise ValueError("At least one persisted scenario is required for precedent capture")
    primary_name = "base" if "base" in scenario_by_name else sorted(scenario_by_name)[0]
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    purchase_price = run.assumptions.get("purchase_price") or deal.target_price
    precedent = DealUnderwritingPrecedentRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        property_id=deal.property_id,
        underwriting_run_id=run.id,
        decision_package_id=package.id,
        investment_decision_id=decision.id,
        model_artifact_id=run.model_artifact_id,
        memo_artifact_id=package.memo_artifact_id,
        property_name=property_row.name if property_row else None,
        asset_class=property_row.asset_class if property_row else None,
        city=property_row.city if property_row else None,
        region=property_row.region if property_row else None,
        country_code=property_row.country_code if property_row else None,
        gross_leasable_area=(
            property_row.gross_leasable_area if property_row else None
        ),
        area_unit=property_row.area_unit if property_row else None,
        deal_name=deal.name,
        deal_type=deal.deal_type,
        currency=deal.currency,
        purchase_price=purchase_price,
        as_of_date=deal.as_of_date,
        recommendation=package.recommendation,
        decision=decision.decision,
        rationale=decision.rationale,
        conditions=list(decision.conditions or []),
        investment_thesis=list(package.investment_thesis or []),
        key_risks=list(package.key_risks or []),
        assumptions=dict(run.assumptions or {}),
        base_metrics=dict(scenario_by_name[primary_name].metrics or {}),
        downside_metrics=dict(
            scenario_by_name["downside"].metrics or {}
        ) if "downside" in scenario_by_name else {},
        upside_metrics=dict(
            scenario_by_name["upside"].metrics or {}
        ) if "upside" in scenario_by_name else {},
        source_snapshot=dict(run.source_snapshot or {}),
        decided_at=decision.decided_at,
    )
    session.add(precedent)
    await session.flush()
    return precedent


def rank_comparable_precedents(
    *,
    deal: DealRow,
    property_row: PropertyRow | None,
    precedents: list[DealUnderwritingPrecedentRow],
) -> list[tuple[DealUnderwritingPrecedentRow, float, list[str]]]:
    """Rank accessible precedents by deterministic CRE comparability signals."""
    ranked = []
    for precedent in precedents:
        score = 0.0
        reasons: list[str] = []
        if precedent.deal_type == deal.deal_type:
            score += 1.5
            reasons.append("same deal type")
        if property_row is not None:
            score += _match(
                property_row.asset_class, precedent.asset_class, 4.0,
                "same asset class", reasons,
            )
            score += _match(
                property_row.city, precedent.city, 2.0, "same city", reasons,
            )
            score += _match(
                property_row.region, precedent.region, 1.0, "same region", reasons,
            )
            score += _match(
                property_row.country_code, precedent.country_code, 0.5,
                "same country", reasons,
            )
        target_price = _decimal(deal.target_price)
        precedent_price = _decimal(precedent.purchase_price)
        if target_price and precedent_price:
            difference = abs(target_price - precedent_price) / max(
                target_price, precedent_price,
            )
            if difference <= Decimal("0.10"):
                score += 2.0
                reasons.append("purchase price within 10%")
            elif difference <= Decimal("0.25"):
                score += 1.0
                reasons.append("purchase price within 25%")
        ranked.append((precedent, round(score, 2), reasons))
    return sorted(
        ranked,
        key=lambda item: (item[1], item[0].decided_at),
        reverse=True,
    )


def _match(left, right, weight, reason, reasons):
    if left and right and str(left).casefold() == str(right).casefold():
        reasons.append(reason)
        return weight
    return 0.0


def _decimal(value) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None
