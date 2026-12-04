"""Empirical proof ledger for CRE professional-production capability.

Architecture and controlled fixtures do not make a capability production
proven. This service aggregates only explicitly classified pilot/client work,
keeps controlled proof separate, and exposes the sample and missing coverage
behind every status.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    DealProductionDeliverableRow,
    DealRow,
    DeliverableAcceptanceRow,
    EvaluationFindingRow,
    HumanReviewSessionRow,
    ProductionCorrectionRow,
    ProductionDeliverableVersionRow,
    ProductionLearningEventRow,
)

EMPIRICAL_EVIDENCE_CLASSES = frozenset({"pilot_evidence", "client_evidence"})
DELEGATION_SIGNALS = frozenset({
    "expand_scope", "repeat_scope", "reduce_scope", "stop_delegating",
})
POSITIVE_DELEGATION_SIGNALS = frozenset({"expand_scope", "repeat_scope"})
DEFAULT_PROOF_THRESHOLDS = {
    "minimum_accepted_deliverables": 20,
    "minimum_review_measurement_coverage": 0.90,
    "minimum_intervention_measurement_coverage": 0.90,
    "minimum_first_pass_customer_acceptance_rate": 0.80,
    "maximum_t3_t4_escapes": 0,
    "minimum_delegation_signals": 5,
    "minimum_positive_delegation_rate": 0.60,
}


async def record_customer_delegation_signal(
    session: AsyncSession,
    *,
    deliverable: DealProductionDeliverableRow,
    version: ProductionDeliverableVersionRow,
    signal: str,
    note: str,
    user_id: str,
) -> ProductionLearningEventRow:
    if signal not in DELEGATION_SIGNALS:
        raise ValueError(f"Unsupported delegation signal: {signal}")
    if version.deliverable_id != deliverable.id:
        raise ValueError("Version does not belong to the deliverable")
    if version.status not in {"accepted", "accepted_with_exceptions"}:
        raise ValueError("Delegation signals require an accepted version")
    if deliverable.evidence_class not in EMPIRICAL_EVIDENCE_CLASSES:
        raise ValueError(
            "Delegation signals require pilot_evidence or client_evidence",
        )
    existing = await session.scalar(select(ProductionLearningEventRow).where(
        ProductionLearningEventRow.tenant_id == deliverable.tenant_id,
        ProductionLearningEventRow.event_type == "customer_delegation_signal",
        ProductionLearningEventRow.source_object_type == "deliverable_version",
        ProductionLearningEventRow.source_object_id == version.id,
    ))
    if existing is not None:
        raise ValueError("A delegation signal already exists for this version")
    row = ProductionLearningEventRow(
        tenant_id=deliverable.tenant_id,
        workspace_id=deliverable.workspace_id,
        deal_id=deliverable.deal_id,
        property_id=deliverable.property_id,
        deliverable_version_id=version.id,
        event_type="customer_delegation_signal",
        source_object_type="deliverable_version",
        source_object_id=version.id,
        client_scope="client_only",
        generalized_use_allowed=False,
        payload={
            "signal": signal,
            "note": note,
            "evidence_class": deliverable.evidence_class,
            "evaluation_mode": deliverable.evaluation_mode,
        },
        source_links={
            "deal_id": deliverable.deal_id,
            "deliverable_id": deliverable.id,
            "deliverable_version_id": version.id,
        },
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def empirical_production_readiness(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_type: str | None = None,
    deliverable_type: str | None = None,
    thresholds: dict[str, float | int] | None = None,
) -> dict[str, Any]:
    """Aggregate an evidence-scoped proof report without inflating fixtures."""
    limits = {**DEFAULT_PROOF_THRESHOLDS, **(thresholds or {})}
    deliverable_query = select(DealProductionDeliverableRow).where(
        DealProductionDeliverableRow.tenant_id == tenant_id,
        DealProductionDeliverableRow.workspace_id == workspace_id,
    )
    if deliverable_type:
        deliverable_query = deliverable_query.where(
            DealProductionDeliverableRow.deliverable_type == deliverable_type,
        )
    deliverables = list((await session.scalars(deliverable_query)).all())
    if deal_type and deliverables:
        deal_ids = list({row.deal_id for row in deliverables})
        deals = list((await session.scalars(select(DealRow).where(
            DealRow.id.in_(deal_ids),
            DealRow.tenant_id == tenant_id,
            DealRow.deal_type == deal_type,
        ))).all())
        allowed_deals = {row.id for row in deals}
        deliverables = [row for row in deliverables if row.deal_id in allowed_deals]

    evidence_counts = Counter(row.evidence_class for row in deliverables)
    mode_counts = Counter(row.evaluation_mode for row in deliverables)
    empirical = [
        row for row in deliverables
        if row.evidence_class in EMPIRICAL_EVIDENCE_CLASSES
    ]
    if not empirical:
        return _empty_report(
            limits=limits,
            deal_type=deal_type,
            deliverable_type=deliverable_type,
            evidence_counts=evidence_counts,
            mode_counts=mode_counts,
        )

    deliverable_ids = [row.id for row in empirical]
    versions = list((await session.scalars(select(
        ProductionDeliverableVersionRow,
    ).where(
        ProductionDeliverableVersionRow.deliverable_id.in_(deliverable_ids),
    ))).all())
    version_ids = [row.id for row in versions]
    if not version_ids:
        return _empty_report(
            limits=limits,
            deal_type=deal_type,
            deliverable_type=deliverable_type,
            evidence_counts=evidence_counts,
            mode_counts=mode_counts,
            empirical_count=len(empirical),
        )

    acceptances = list((await session.scalars(select(
        DeliverableAcceptanceRow,
    ).where(
        DeliverableAcceptanceRow.deliverable_version_id.in_(version_ids),
    ))).all())
    reviews = list((await session.scalars(select(HumanReviewSessionRow).where(
        HumanReviewSessionRow.deliverable_version_id.in_(version_ids),
    ))).all())
    findings = list((await session.scalars(select(EvaluationFindingRow).where(
        EvaluationFindingRow.deliverable_version_id.in_(version_ids),
    ))).all())
    corrections = list((await session.scalars(select(ProductionCorrectionRow).where(
        ProductionCorrectionRow.deliverable_version_id.in_(version_ids),
    ))).all())
    delegation_events = list((await session.scalars(select(
        ProductionLearningEventRow,
    ).where(
        ProductionLearningEventRow.tenant_id == tenant_id,
        ProductionLearningEventRow.workspace_id == workspace_id,
        ProductionLearningEventRow.event_type == "customer_delegation_signal",
        ProductionLearningEventRow.deliverable_version_id.in_(version_ids),
    ))).all())

    version_by_id = {row.id: row for row in versions}
    versions_by_deliverable: dict[str, list[ProductionDeliverableVersionRow]] = (
        defaultdict(list)
    )
    for version in versions:
        versions_by_deliverable[version.deliverable_id].append(version)
    acceptances_by_deliverable: dict[str, list[DeliverableAcceptanceRow]] = (
        defaultdict(list)
    )
    for acceptance in acceptances:
        version = version_by_id[acceptance.deliverable_version_id]
        acceptances_by_deliverable[version.deliverable_id].append(acceptance)
    correction_counts = Counter(row.deliverable_version_id for row in corrections)
    reviews_by_version: dict[str, list[HumanReviewSessionRow]] = defaultdict(list)
    for review in reviews:
        reviews_by_version[review.deliverable_version_id].append(review)

    accepted: list[tuple[DealProductionDeliverableRow, ProductionDeliverableVersionRow, DeliverableAcceptanceRow]] = []
    submitted_count = 0
    first_pass_count = 0
    zero_rework_count = 0
    turnaround_hours: list[float] = []
    customer_minutes: list[float] = []
    total_minutes: list[float] = []
    senior_escalations = 0
    measured_review_count = 0
    measured_intervention_count = 0
    zero_intervention_count = 0
    costs: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))

    deliverable_by_id = {row.id: row for row in empirical}
    for deliverable_id, decisions in acceptances_by_deliverable.items():
        submitted_count += 1
        ordered = sorted(decisions, key=lambda row: _aware(row.decided_at))
        latest = ordered[-1]
        if latest.decision not in {"accepted", "accepted_with_exceptions"}:
            continue
        version = version_by_id[latest.deliverable_version_id]
        deliverable = deliverable_by_id[deliverable_id]
        accepted.append((deliverable, version, latest))
        turnaround_hours.append(max(
            0.0,
            (_aware(latest.decided_at) - _aware(deliverable.created_at)).total_seconds()
            / 3600,
        ))
        if version.version == 1 and len(ordered) == 1:
            first_pass_count += 1
            if correction_counts[version.id] == 0:
                zero_rework_count += 1
        version_reviews = reviews_by_version[version.id]
        if version_reviews:
            measured_review_count += 1
        customer_seconds = sum(row.active_seconds for row in version_reviews)
        customer_minutes.append(customer_seconds / 60)
        total_minutes.append(customer_seconds / 60)
        senior_escalations += sum(
            bool(row.senior_escalation_required) for row in version_reviews
        )
        for review in version_reviews:
            if review.cost_rate_per_hour is None or not review.cost_currency:
                continue
            costs[review.cost_currency] += (
                Decimal(review.active_seconds) / Decimal(3600)
                * review.cost_rate_per_hour
            )
        if version.manual_production_intervention_count is not None:
            measured_intervention_count += 1
            if version.manual_production_intervention_count == 0:
                zero_intervention_count += 1

    accepted_count = len(accepted)
    escaped_counts = Counter(
        row.severity for row in findings if row.escaped_delivery
    )
    finding_counts = Counter(row.severity for row in findings)
    root_causes = Counter(
        row.root_cause for row in corrections if row.root_cause
    )
    delegation_counts = Counter(
        str((row.payload or {}).get("signal") or "unknown")
        for row in delegation_events
    )
    positive_delegation = sum(
        delegation_counts[signal] for signal in POSITIVE_DELEGATION_SIGNALS
    )
    delegation_total = sum(delegation_counts.values())

    rates = {
        "final_acceptance_rate": _ratio(accepted_count, submitted_count),
        "first_pass_customer_acceptance_rate": _ratio(
            first_pass_count, accepted_count,
        ),
        "zero_rework_acceptance_rate": _ratio(zero_rework_count, accepted_count),
        "review_measurement_coverage": _ratio(
            measured_review_count, accepted_count,
        ),
        "intervention_measurement_coverage": _ratio(
            measured_intervention_count, accepted_count,
        ),
        "zero_intervention_completion_rate": _ratio(
            zero_intervention_count, measured_intervention_count,
        ),
        "positive_delegation_rate": _ratio(
            positive_delegation, delegation_total,
        ),
    }
    gates = {
        "accepted_sample": accepted_count >= limits["minimum_accepted_deliverables"],
        "review_measurement": (
            rates["review_measurement_coverage"] is not None
            and rates["review_measurement_coverage"]
            >= limits["minimum_review_measurement_coverage"]
        ),
        "intervention_measurement": (
            rates["intervention_measurement_coverage"] is not None
            and rates["intervention_measurement_coverage"]
            >= limits["minimum_intervention_measurement_coverage"]
        ),
        "first_pass_acceptance": (
            rates["first_pass_customer_acceptance_rate"] is not None
            and rates["first_pass_customer_acceptance_rate"]
            >= limits["minimum_first_pass_customer_acceptance_rate"]
        ),
        "material_escape": sum(escaped_counts[key] for key in ("t3", "t4"))
        <= limits["maximum_t3_t4_escapes"],
        "delegation_sample": delegation_total >= limits["minimum_delegation_signals"],
        "positive_delegation": (
            rates["positive_delegation_rate"] is not None
            and rates["positive_delegation_rate"]
            >= limits["minimum_positive_delegation_rate"]
        ),
    }
    if accepted_count == 0:
        status = "not_proven"
    elif not gates["accepted_sample"]:
        status = "insufficient_sample"
    elif all(gates.values()):
        status = "empirically_supported_for_scoped_review"
    else:
        status = "thresholds_not_met"

    return {
        "status": status,
        "claim_boundary": (
            "This status applies only to the selected evidence class, Deal type, "
            "deliverable type and observed sample. It does not transfer human "
            "decision authority or establish universal production readiness."
        ),
        "filters": {
            "deal_type": deal_type,
            "deliverable_type": deliverable_type,
            "empirical_evidence_classes": sorted(EMPIRICAL_EVIDENCE_CLASSES),
        },
        "sample": {
            "all_deliverables": len(deliverables),
            "empirical_deliverables": len(empirical),
            "submitted_for_acceptance": submitted_count,
            "accepted_deliverables": accepted_count,
            "evidence_class_counts": dict(sorted(evidence_counts.items())),
            "evaluation_mode_counts": dict(sorted(mode_counts.items())),
        },
        "rates": rates,
        "time": {
            "median_turnaround_hours": _median(turnaround_hours),
            "median_customer_review_minutes": _median(customer_minutes),
            "median_total_review_minutes": _median(total_minutes),
            "senior_escalations": senior_escalations,
        },
        "quality": {
            "finding_counts": _severity_counts(finding_counts),
            "escaped_finding_counts": _severity_counts(escaped_counts),
            "t3_t4_escape_count": sum(
                escaped_counts[key] for key in ("t3", "t4")
            ),
            "correction_count": len(corrections),
            "correction_root_causes": dict(root_causes.most_common()),
        },
        "human_review_cost_per_accepted_deliverable": [
            {
                "currency": currency,
                "amount": str((amount / accepted_count).quantize(Decimal("0.01"))),
            }
            for currency, amount in sorted(costs.items())
            if accepted_count
        ],
        "delegation": {
            "signal_count": delegation_total,
            "signals": dict(sorted(delegation_counts.items())),
            "positive_signal_count": positive_delegation,
        },
        "thresholds": limits,
        "gates": gates,
        "methodology": {
            "first_pass_customer_acceptance": (
                "The first recorded customer decision accepted version 1."
            ),
            "zero_rework_acceptance": (
                "First-pass customer acceptance with no recorded production correction."
            ),
            "turnaround": (
                "Hours from deliverable creation to the final accepted version decision."
            ),
            "zero_intervention": (
                "Accepted versions explicitly measured with zero manual production "
                "interventions; missing measurements are excluded and reported as coverage."
            ),
        },
    }


def _empty_report(
    *,
    limits: dict[str, float | int],
    deal_type: str | None,
    deliverable_type: str | None,
    evidence_counts: Counter,
    mode_counts: Counter,
    empirical_count: int = 0,
) -> dict[str, Any]:
    return {
        "status": "not_proven",
        "claim_boundary": (
            "Controlled fixtures are not customer evidence. No empirical production "
            "claim is supported by the selected sample."
        ),
        "filters": {
            "deal_type": deal_type,
            "deliverable_type": deliverable_type,
            "empirical_evidence_classes": sorted(EMPIRICAL_EVIDENCE_CLASSES),
        },
        "sample": {
            "all_deliverables": sum(evidence_counts.values()),
            "empirical_deliverables": empirical_count,
            "submitted_for_acceptance": 0,
            "accepted_deliverables": 0,
            "evidence_class_counts": dict(sorted(evidence_counts.items())),
            "evaluation_mode_counts": dict(sorted(mode_counts.items())),
        },
        "rates": {},
        "time": {},
        "quality": {},
        "human_review_cost_per_accepted_deliverable": [],
        "delegation": {"signal_count": 0, "signals": {}, "positive_signal_count": 0},
        "thresholds": limits,
        "gates": {key: False for key in (
            "accepted_sample", "review_measurement", "intervention_measurement",
            "first_pass_acceptance", "material_escape", "delegation_sample",
            "positive_delegation",
        )},
        "methodology": {},
    }


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _median(values: list[float]) -> float | None:
    return round(float(median(values)), 2) if values else None


def _severity_counts(counts: Counter) -> dict[str, int]:
    return {severity: int(counts[severity]) for severity in ("t0", "t1", "t2", "t3", "t4")}


__all__ = [
    "DEFAULT_PROOF_THRESHOLDS",
    "DELEGATION_SIGNALS",
    "empirical_production_readiness",
    "record_customer_delegation_signal",
]
