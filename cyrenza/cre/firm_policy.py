"""Versioned, deterministic execution of institutional CRE policy."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealDocumentRow,
    DealPolicyEvaluationRow,
    DealPolicyExceptionRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    PropertyRow,
    WorkspaceRow,
)

RULE_TYPES = {
    "required_evidence",
    "threshold",
    "required_scenario",
    "prohibited_condition",
    "escalation_trigger",
    "required_approval",
    "decision_authority",
}
OPERATORS = {"eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in"}
RULE_SEVERITIES = {"information", "warning", "blocking"}


class FirmPolicyConflictError(ValueError):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


def operating_variance_scope(instruction: str) -> bool:
    """Conservative scope for operating.* variance rules, not capability routing.

    Money, a lease's expense clause or a development budget alone do not make
    an assignment an operating-results reconciliation. Unknown scope is not
    permission to apply a numerical operating threshold.
    """
    text = instruction.casefold()
    operating = bool(re.search(r"\b(?:operating|opex|t[- ]?12)\b", text))
    variance_work = bool(re.search(r"\b(?:variances?|reconcil\w*|actuals?|budgets?)\b", text))
    if operating and variance_work:
        return True
    other_work = re.search(r"\b(?:leases?|rent[ -]?roll|construction|development|draws?|lenders?|loans?|financing)\b", text)
    return not other_work and bool(re.search(r"\bactuals?\b", text) and re.search(r"\bbudgets?\b", text))


def validate_rule_definition(rule_type: str, definition: dict[str, Any]) -> None:
    if rule_type not in RULE_TYPES:
        raise ValueError("Unsupported policy rule type")
    if rule_type == "required_evidence":
        kinds = definition.get("document_kinds")
        if not isinstance(kinds, list) or not kinds or not all(isinstance(v, str) for v in kinds):
            raise ValueError("required_evidence requires document_kinds")
        minimum = definition.get("minimum_each", 1)
        if not isinstance(minimum, int) or minimum < 1:
            raise ValueError("minimum_each must be a positive integer")
        return
    if rule_type == "required_scenario":
        names = definition.get("scenario_names")
        if not isinstance(names, list) or not names or not all(isinstance(v, str) for v in names):
            raise ValueError("required_scenario requires scenario_names")
        return
    if rule_type == "required_approval":
        if not isinstance(definition.get("checkpoint_name"), str):
            raise ValueError("required_approval requires checkpoint_name")
        expected = definition.get("allowed_statuses", ["approved", "conditional"])
        if not isinstance(expected, list) or not expected:
            raise ValueError("allowed_statuses must be a non-empty list")
        return
    if rule_type == "decision_authority":
        from cyrenza.cre.decision_authority import (
            validate_decision_authority_definition,
        )

        validate_decision_authority_definition(definition)
        return
    path = definition.get("path")
    operator = definition.get("operator")
    if not isinstance(path, str) or not path:
        raise ValueError(f"{rule_type} requires path")
    if operator not in OPERATORS:
        raise ValueError(f"{rule_type} requires a supported operator")
    if "value" not in definition:
        raise ValueError(f"{rule_type} requires value")


async def activate_policy_version(
    session: AsyncSession,
    *,
    version: FirmPolicyVersionRow,
    user_id: str,
    effective_from: datetime | None = None,
) -> FirmPolicyVersionRow:
    if version.status != "draft":
        raise FirmPolicyConflictError("Only draft policy versions can be activated")
    rule_count = int(
        await session.scalar(
            select(func.count()).select_from(FirmPolicyRuleRow).where(FirmPolicyRuleRow.policy_version_id == version.id)
        )
        or 0
    )
    if rule_count == 0:
        raise FirmPolicyConflictError("A policy version requires at least one rule")
    now = effective_from or utcnow()
    previous = list(
        (
            await session.scalars(
                select(FirmPolicyVersionRow).where(
                    FirmPolicyVersionRow.policy_set_id == version.policy_set_id,
                    FirmPolicyVersionRow.status == "active",
                )
            )
        ).all()
    )
    for row in previous:
        row.status = "retired"
        row.effective_to = now
    version.status = "active"
    version.effective_from = now
    version.activated_by_user_id = user_id
    version.activated_at = utcnow()
    await session.flush()
    return version


async def active_policy_versions_for_deal(
    session: AsyncSession,
    *,
    deal: DealRow,
) -> list[FirmPolicyVersionRow]:
    prop = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
    now = utcnow()
    rows = list(
        (
            await session.scalars(
                select(FirmPolicyVersionRow).where(
                    FirmPolicyVersionRow.tenant_id == deal.tenant_id,
                    FirmPolicyVersionRow.status == "active",
                    FirmPolicyVersionRow.effective_from <= now,
                    or_(FirmPolicyVersionRow.effective_to.is_(None), FirmPolicyVersionRow.effective_to > now),
                )
            )
        ).all()
    )
    return [row for row in rows if _scope_matches(row.scope or {}, deal, prop)]


async def list_firm_standard_rows(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_ids: list[str],
    status: str,
    query: str | None,
) -> list[tuple[FirmPolicyVersionRow, FirmPolicySetRow, WorkspaceRow]]:
    """Load governed Firm Standards without leaking query composition into a router."""
    if not workspace_ids:
        return []
    stmt = (
        select(FirmPolicyVersionRow, FirmPolicySetRow, WorkspaceRow)
        .join(
            FirmPolicySetRow,
            FirmPolicySetRow.id == FirmPolicyVersionRow.policy_set_id,
        )
        .join(WorkspaceRow, WorkspaceRow.id == FirmPolicyVersionRow.workspace_id)
        .where(
            FirmPolicyVersionRow.tenant_id == tenant_id,
            FirmPolicyVersionRow.workspace_id.in_(workspace_ids),
            FirmPolicyVersionRow.status == status,
        )
    )
    if query:
        search = f"%{query}%"
        stmt = stmt.where(
            FirmPolicySetRow.name.ilike(search)
            | FirmPolicySetRow.description.ilike(search)
            | FirmPolicyVersionRow.change_summary.ilike(search)
        )
    result = await session.execute(
        stmt.order_by(
            FirmPolicyVersionRow.effective_from.desc().nulls_last(),
            FirmPolicySetRow.name,
        )
    )
    return [
        (version, policy_set, workspace)
        for version, policy_set, workspace in result.all()
    ]


async def get_firm_standard_row(
    session: AsyncSession,
    *,
    tenant_id: str,
    policy_version_id: str,
) -> tuple[FirmPolicyVersionRow, FirmPolicySetRow, WorkspaceRow] | None:
    """Load one published Firm Standard and its named ownership context."""
    result = await session.execute(
        select(FirmPolicyVersionRow, FirmPolicySetRow, WorkspaceRow)
        .join(
            FirmPolicySetRow,
            FirmPolicySetRow.id == FirmPolicyVersionRow.policy_set_id,
        )
        .join(
            WorkspaceRow,
            WorkspaceRow.id == FirmPolicyVersionRow.workspace_id,
        )
        .where(
            FirmPolicyVersionRow.id == policy_version_id,
            FirmPolicyVersionRow.tenant_id == tenant_id,
            FirmPolicyVersionRow.status.in_({"active", "retired"}),
        )
    )
    row = result.one_or_none()
    if row is None:
        return None
    version, policy_set, workspace = row
    return version, policy_set, workspace


async def evaluate_active_policies(
    session: AsyncSession,
    *,
    deal: DealRow,
    user_id: str | None,
    underwriting_run: DealUnderwritingRunRow | None = None,
    decision_package: DealDecisionPackageRow | None = None,
    deliverable_version_id: str | None = None,
    evaluation_phase: str | None = None,
) -> list[DealPolicyEvaluationRow]:
    versions = await active_policy_versions_for_deal(session, deal=deal)
    results = []
    for version in versions:
        results.append(
            await evaluate_policy_version(
                session,
                deal=deal,
                policy_version=version,
                user_id=user_id,
                underwriting_run=underwriting_run,
                decision_package=decision_package,
                deliverable_version_id=deliverable_version_id,
                evaluation_phase=evaluation_phase,
            )
        )
    return results


async def evaluate_pinned_decision_policies(
    session: AsyncSession,
    *,
    deal: DealRow,
    decision_package: DealDecisionPackageRow,
    user_id: str | None,
    underwriting_run: DealUnderwritingRunRow | None = None,
    deliverable_version_id: str | None = None,
) -> list[DealPolicyEvaluationRow]:
    """Re-evaluate the exact policy versions pinned when a package was produced.

    A final Decision must not silently move to a newer standard because the
    firm activated another policy version while the package was in review.
    """
    evaluation_ids = [str(value) for value in decision_package.policy_evaluation_ids or []]
    prior_evaluations: list[DealPolicyEvaluationRow] = []
    if evaluation_ids:
        rows = list(
            (
                await session.scalars(
                    select(DealPolicyEvaluationRow).where(
                        DealPolicyEvaluationRow.id.in_(evaluation_ids),
                        DealPolicyEvaluationRow.tenant_id == deal.tenant_id,
                        DealPolicyEvaluationRow.workspace_id == deal.workspace_id,
                        DealPolicyEvaluationRow.deal_id == deal.id,
                        DealPolicyEvaluationRow.decision_package_id == decision_package.id,
                    )
                )
            ).all()
        )
        rows_by_id = {row.id: row for row in rows}
        prior_evaluations = [rows_by_id[row_id] for row_id in evaluation_ids if row_id in rows_by_id]

    policy_version_ids = [row.policy_version_id for row in prior_evaluations]
    if decision_package.authority_policy_version_id:
        policy_version_ids.append(decision_package.authority_policy_version_id)
    policy_version_ids = list(dict.fromkeys(policy_version_ids))
    if not policy_version_ids:
        raise FirmPolicyConflictError(
            "This Decision package has no pinned Firm Policy versions",
        )

    versions = list(
        (
            await session.scalars(
                select(FirmPolicyVersionRow).where(
                    FirmPolicyVersionRow.id.in_(policy_version_ids),
                    FirmPolicyVersionRow.tenant_id == deal.tenant_id,
                    FirmPolicyVersionRow.workspace_id == deal.workspace_id,
                )
            )
        ).all()
    )
    versions_by_id = {row.id: row for row in versions}
    missing = [row_id for row_id in policy_version_ids if row_id not in versions_by_id]
    if missing:
        raise FirmPolicyConflictError(
            "A Firm Policy version pinned to this Decision package is unavailable",
        )

    results: list[DealPolicyEvaluationRow] = []
    for version_id in policy_version_ids:
        results.append(
            await evaluate_policy_version(
                session,
                deal=deal,
                policy_version=versions_by_id[version_id],
                user_id=user_id,
                underwriting_run=underwriting_run,
                decision_package=decision_package,
                deliverable_version_id=deliverable_version_id,
                evaluation_phase="decision",
            )
        )
    return results


async def evaluate_policy_version(
    session: AsyncSession,
    *,
    deal: DealRow,
    policy_version: FirmPolicyVersionRow,
    user_id: str | None,
    underwriting_run: DealUnderwritingRunRow | None = None,
    decision_package: DealDecisionPackageRow | None = None,
    deliverable_version_id: str | None = None,
    evaluation_phase: str | None = None,
) -> DealPolicyEvaluationRow:
    prop = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
    if policy_version.tenant_id != deal.tenant_id or policy_version.workspace_id != deal.workspace_id:
        raise ValueError("Policy version and Deal must share a workspace")
    if not _scope_matches(policy_version.scope or {}, deal, prop):
        raise ValueError("Policy version does not apply to this Deal")
    rules = list(
        (
            await session.scalars(
                select(FirmPolicyRuleRow)
                .where(FirmPolicyRuleRow.policy_version_id == policy_version.id)
                .order_by(FirmPolicyRuleRow.position, FirmPolicyRuleRow.rule_code)
            )
        ).all()
    )
    context = await build_policy_context(
        session,
        deal=deal,
        prop=prop,
        underwriting_run=underwriting_run,
        decision_package=decision_package,
        evaluation_phase=evaluation_phase or ("decision" if decision_package is not None else "analysis"),
    )
    results = [_evaluate_rule(rule, context) for rule in rules]
    approved_exceptions = list(
        (
            await session.execute(
                select(DealPolicyExceptionRow, DealPolicyEvaluationRow)
                .join(
                    DealPolicyEvaluationRow,
                    DealPolicyEvaluationRow.id == DealPolicyExceptionRow.policy_evaluation_id,
                )
                .where(
                    DealPolicyExceptionRow.deal_id == deal.id,
                    DealPolicyExceptionRow.status == "approved",
                    DealPolicyEvaluationRow.policy_version_id == policy_version.id,
                )
            )
        ).all()
    )
    approved_by_rule = {exception.policy_rule_id: exception for exception, _ in approved_exceptions}
    if approved_by_rule:
        carried = []
        for item in results:
            result = dict(item)
            exception = approved_by_rule.get(result["rule_id"])
            if exception is not None and result["status"] in {"failed", "requires_exception_approval"}:
                result["status"] = "passed_by_exception"
                result["exception"] = {
                    "exception_id": exception.id,
                    "status": "approved",
                    "decided_by_user_id": exception.decided_by_user_id,
                    "decided_at": (exception.decided_at.isoformat() if exception.decided_at else None),
                    "carried_forward": True,
                }
            carried.append(result)
        results = carried
    status = _overall_status(results)
    row = DealPolicyEvaluationRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        policy_version_id=policy_version.id,
        underwriting_run_id=underwriting_run.id if underwriting_run else None,
        decision_package_id=decision_package.id if decision_package else None,
        deliverable_version_id=deliverable_version_id,
        status=status,
        context_snapshot=context,
        results=results,
        evaluated_by="policy_engine",
        evaluated_at=utcnow(),
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def build_policy_context(
    session: AsyncSession,
    *,
    deal: DealRow,
    prop: PropertyRow | None,
    underwriting_run: DealUnderwritingRunRow | None,
    decision_package: DealDecisionPackageRow | None,
    evaluation_phase: str,
) -> dict[str, Any]:
    documents = list(
        (
            await session.scalars(
                select(DealDocumentRow).where(
                    DealDocumentRow.tenant_id == deal.tenant_id,
                    DealDocumentRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    counts: dict[str, int] = {}
    for document in documents:
        if document.extraction_status not in {"failed", "pending"}:
            counts[document.document_kind] = counts.get(document.document_kind, 0) + 1
    scenarios = []
    if underwriting_run is not None:
        scenarios = list(
            (
                await session.scalars(
                    select(DealUnderwritingScenarioRow).where(
                        DealUnderwritingScenarioRow.underwriting_run_id == underwriting_run.id
                    )
                )
            ).all()
        )
    checkpoints = []
    if decision_package is not None:
        checkpoints = list(
            (
                await session.scalars(
                    select(DealApprovalCheckpointRow).where(
                        DealApprovalCheckpointRow.decision_package_id == decision_package.id
                    )
                )
            ).all()
        )
    return {
        "captured_at": utcnow().isoformat(),
        "evaluation_phase": evaluation_phase,
        "deal": {
            "id": deal.id,
            "deal_type": deal.deal_type,
            "stage": deal.stage,
            "status": deal.status,
            "currency": deal.currency,
            "target_price": _number(deal.target_price),
            "metadata": deal.metadata_ or {},
        },
        "property": {
            "id": prop.id,
            "asset_class": prop.asset_class,
            "city": prop.city,
            "region": prop.region,
            "country_code": prop.country_code,
            "gross_leasable_area": _number(prop.gross_leasable_area),
            "metadata": prop.metadata_ or {},
        }
        if prop
        else {},
        "evidence": {
            "document_counts": counts,
            "document_ids": [row.id for row in documents],
        },
        "analysis": {
            "run_id": underwriting_run.id if underwriting_run else None,
            "status": underwriting_run.status if underwriting_run else None,
            "review_status": underwriting_run.review_status if underwriting_run else None,
            "assumptions": underwriting_run.assumptions if underwriting_run else {},
            "metrics": underwriting_run.metrics if underwriting_run else {},
            "readiness": underwriting_run.readiness if underwriting_run else {},
            "scenario_names": [row.scenario_name for row in scenarios],
            "scenarios": {
                row.scenario_name: {"assumptions": row.assumptions, "metrics": row.metrics} for row in scenarios
            },
        },
        "decision": {
            "package_id": decision_package.id if decision_package else None,
            "status": decision_package.status if decision_package else None,
            "recommendation": decision_package.recommendation if decision_package else None,
            "decision_gate_type": (
                decision_package.decision_gate_type if decision_package else None
            ),
            "authority_policy_version_id": (
                decision_package.authority_policy_version_id
                if decision_package else None
            ),
            "authority_rule_id": (
                decision_package.authority_rule_id if decision_package else None
            ),
            "authority": (
                decision_package.authority_snapshot if decision_package else {}
            ),
            "checkpoints": [
                {
                    "authority_checkpoint_code": row.authority_checkpoint_code,
                    "name": row.name,
                    "required_role": row.required_role,
                    "status": row.status,
                    "assigned_user_id": row.assigned_user_id,
                }
                for row in checkpoints
            ],
        },
    }


async def request_policy_exception(
    session: AsyncSession,
    *,
    evaluation: DealPolicyEvaluationRow,
    rule: FirmPolicyRuleRow,
    user_id: str,
    rationale: str,
) -> DealPolicyExceptionRow:
    result = next((item for item in evaluation.results if item["rule_id"] == rule.id), None)
    if result is None or result["status"] == "passed":
        raise FirmPolicyConflictError("Only a failed applicable rule may receive an exception")
    if not rule.exception_permitted:
        raise FirmPolicyConflictError("This rule does not permit an exception")
    existing = await session.scalar(
        select(DealPolicyExceptionRow).where(
            DealPolicyExceptionRow.policy_evaluation_id == evaluation.id,
            DealPolicyExceptionRow.policy_rule_id == rule.id,
        )
    )
    if existing is not None:
        raise FirmPolicyConflictError("An exception already exists for this rule")
    row = DealPolicyExceptionRow(
        tenant_id=evaluation.tenant_id,
        workspace_id=evaluation.workspace_id,
        deal_id=evaluation.deal_id,
        policy_evaluation_id=evaluation.id,
        policy_rule_id=rule.id,
        status="pending",
        rationale=rationale,
        requested_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def decide_policy_exception(
    session: AsyncSession,
    *,
    exception: DealPolicyExceptionRow,
    evaluation: DealPolicyEvaluationRow,
    user_id: str,
    decision: str,
    note: str,
) -> DealPolicyExceptionRow:
    if exception.status != "pending":
        raise FirmPolicyConflictError("Policy exception has already been decided")
    if decision not in {"approved", "declined"}:
        raise ValueError("Exception decision must be approved or declined")
    exception.status = decision
    exception.decided_by_user_id = user_id
    exception.decision_note = note
    exception.decided_at = utcnow()
    updated_results = []
    for item in evaluation.results:
        result = dict(item)
        if result["rule_id"] == exception.policy_rule_id:
            result["exception"] = {
                "exception_id": exception.id,
                "status": decision,
                "decided_by_user_id": user_id,
                "decided_at": exception.decided_at.isoformat(),
            }
            if decision == "approved":
                result["status"] = "passed_by_exception"
        updated_results.append(result)
    evaluation.results = updated_results
    evaluation.status = _overall_status(updated_results)
    await session.flush()
    return exception


def _evaluate_rule(rule: FirmPolicyRuleRow, context: dict[str, Any]) -> dict[str, Any]:
    definition = rule.definition or {}
    validate_rule_definition(rule.rule_type, definition)
    applies_at = definition.get("applies_at")
    if applies_at and applies_at not in {"all", context["evaluation_phase"]}:
        return {
            "rule_id": rule.id,
            "rule_code": rule.rule_code,
            "category": rule.category,
            "rule_type": rule.rule_type,
            "severity": rule.severity,
            "title": rule.title,
            "status": "not_applicable",
            "message": "Policy rule does not apply at this production phase.",
            "actual": context["evaluation_phase"],
            "expected": applies_at,
            "exception_permitted": rule.exception_permitted,
            "required_approval_role": rule.required_approval_role,
        }
    if rule.rule_type in {"required_approval", "decision_authority"} and (
        context["evaluation_phase"] != "decision"
    ):
        return {
            "rule_id": rule.id,
            "rule_code": rule.rule_code,
            "category": rule.category,
            "rule_type": rule.rule_type,
            "severity": rule.severity,
            "title": rule.title,
            "status": "not_applicable",
            "message": "Decision policy is evaluated against a Decision package.",
            "actual": context["evaluation_phase"],
            "expected": "decision",
            "exception_permitted": rule.exception_permitted,
            "required_approval_role": rule.required_approval_role,
        }
    status = "not_evaluated"
    actual: Any = None
    expected: Any = definition
    if rule.rule_type == "required_evidence":
        counts = context["evidence"]["document_counts"]
        minimum = definition.get("minimum_each", 1)
        missing = [kind for kind in definition["document_kinds"] if counts.get(kind, 0) < minimum]
        actual = {kind: counts.get(kind, 0) for kind in definition["document_kinds"]}
        status = "requires_evidence" if missing else "passed"
    elif rule.rule_type == "required_scenario":
        names = set(context["analysis"]["scenario_names"])
        missing = [name for name in definition["scenario_names"] if name not in names]
        actual = sorted(names)
        status = "failed" if missing else "passed"
    elif rule.rule_type == "required_approval":
        checkpoint = next(
            (
                row
                for row in context["decision"]["checkpoints"]
                if row["name"].casefold() == definition["checkpoint_name"].casefold()
            ),
            None,
        )
        actual = checkpoint
        if checkpoint is None:
            status = "not_evaluated" if context["decision"]["package_id"] is None else "failed"
        else:
            status = (
                "passed"
                if checkpoint["status"] in definition.get("allowed_statuses", ["approved", "conditional"])
                else "failed"
            )
    elif rule.rule_type == "decision_authority":
        authority = context["decision"]["authority"]
        actual = authority
        if context["decision"]["package_id"] is None:
            status = "not_evaluated"
        elif (
            definition.get("decision_gate_types")
            and context["decision"]["decision_gate_type"]
            not in definition["decision_gate_types"]
        ):
            status = "not_applicable"
        elif context["decision"]["authority_rule_id"] != rule.id:
            status = "failed"
        else:
            status = "passed"
    else:
        actual = _read_path(context, definition["path"])
        if actual is _MISSING:
            status = "not_evaluated"
            actual = None
        else:
            matched = _compare(actual, definition["operator"], definition["value"])
            if rule.rule_type == "prohibited_condition":
                status = "failed" if matched else "passed"
            elif rule.rule_type == "escalation_trigger":
                status = "requires_exception_approval" if matched else "passed"
            else:
                status = "passed" if matched else "failed"
    if status in {"failed", "requires_evidence", "requires_exception_approval"}:
        message = rule.failure_message
    elif status == "not_evaluated":
        message = "Required Deal state is not yet available for evaluation."
    elif status == "not_applicable":
        message = "Policy rule does not apply to this Decision gate."
    else:
        message = "Policy requirement passed."
    return {
        "rule_id": rule.id,
        "rule_code": rule.rule_code,
        "category": rule.category,
        "rule_type": rule.rule_type,
        "severity": rule.severity,
        "title": rule.title,
        "status": status,
        "message": message,
        "actual": actual,
        "expected": expected,
        "exception_permitted": rule.exception_permitted,
        "required_approval_role": rule.required_approval_role,
    }


def _overall_status(results: list[dict[str, Any]]) -> str:
    active = [item for item in results if item["status"] not in {"passed_by_exception", "not_applicable"}]
    if any(item["status"] == "failed" and item["severity"] == "blocking" for item in active):
        return "failed"
    if any(item["status"] == "requires_evidence" for item in active):
        return "requires_evidence"
    if any(item["status"] in {"requires_exception_approval", "failed"} for item in active):
        return "requires_exception_approval"
    if any(item["status"] == "not_evaluated" for item in active):
        return "not_evaluated"
    return "passed"


def _scope_matches(scope: dict[str, Any], deal: DealRow, prop: PropertyRow | None) -> bool:
    mappings = {
        "deal_types": deal.deal_type,
        "asset_classes": prop.asset_class if prop else None,
        "countries": prop.country_code if prop else None,
        "regions": prop.region if prop else None,
        "cities": prop.city if prop else None,
    }
    for key, actual in mappings.items():
        allowed = scope.get(key)
        if allowed and actual not in allowed:
            return False
    price = _decimal(deal.target_price)
    minimum = _decimal(scope.get("min_transaction_size"))
    maximum = _decimal(scope.get("max_transaction_size"))
    if minimum is not None and (price is None or price < minimum):
        return False
    if maximum is not None and (price is None or price > maximum):
        return False
    return True


class _Missing:
    pass


_MISSING = _Missing()


def _read_path(value: dict[str, Any], path: str) -> Any:
    current: Any = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


def _compare(actual: Any, operator: str, expected: Any) -> bool:
    if operator == "eq":
        return actual == expected
    if operator == "ne":
        return actual != expected
    if operator == "in":
        return actual in expected
    if operator == "not_in":
        return actual not in expected
    left = _decimal(actual)
    right = _decimal(expected)
    if left is None or right is None:
        return False
    return {
        "gt": left > right,
        "gte": left >= right,
        "lt": left < right,
        "lte": left <= right,
    }[operator]


def evaluate_policy_value(actual: Any, operator: str, expected: Any) -> bool:
    """Evaluate one policy operand through the same closed operator registry."""
    if operator not in OPERATORS:
        raise ValueError("Unsupported policy operator")
    return _compare(actual, operator, expected)


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _number(value: Any) -> float | None:
    decimal = _decimal(value)
    return float(decimal) if decimal is not None else None
