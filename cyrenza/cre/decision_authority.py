"""Versioned, deterministic authority resolution for CRE Deal decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.firm_policy import active_policy_versions_for_deal
from cyrenza.models import (
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealRow,
    FirmPolicyRuleRow,
)

AUTHORITY_MODES = {
    "authorized_principal",
    "delegated_individual",
    "independent_approver",
    "multi_stage",
    "committee",
}
CHECKPOINT_DECISIONS = {
    "pending",
    "approved",
    "declined",
    "conditional",
    "abstained",
    "recused",
}
AFFIRMATIVE_DECISIONS = {"approved", "conditional"}
WORKSPACE_ROLES = {"viewer", "editor", "admin", "owner"}


class DecisionAuthorityConflictError(ValueError):
    """Raised when configured authority cannot govern the requested action."""


@dataclass(frozen=True)
class DecisionAuthorityResolution:
    configured: bool
    status: str
    policy_version_id: str | None
    policy_rule_id: str | None
    rule_code: str | None
    title: str
    mode: str | None
    requirements: dict[str, Any]
    reason: str

    def snapshot(self) -> dict[str, Any]:
        return {
            "configured": self.configured,
            "status": self.status,
            "policy_version_id": self.policy_version_id,
            "policy_rule_id": self.policy_rule_id,
            "rule_code": self.rule_code,
            "title": self.title,
            "mode": self.mode,
            "requirements": self.requirements,
            "reason": self.reason,
        }


def validate_decision_authority_definition(definition: dict[str, Any]) -> None:
    mode = definition.get("mode")
    if mode not in AUTHORITY_MODES:
        raise ValueError("decision_authority requires a supported mode")

    _required_bool(definition, "allow_preparer_to_record")
    _required_bool(definition, "finalizer_must_be_approved_checkpoint")
    _required_bool(definition, "all_assigned_must_decide")
    _required_bool(definition, "decline_is_veto")
    _required_bool(definition, "conditional_votes_require_final_conditions")
    _required_bool(definition, "abstentions_count_for_quorum")
    _required_bool(definition, "allow_additional_checkpoints")

    roles = definition.get("permitted_recorder_workspace_roles")
    if (
        not isinstance(roles, list)
        or not roles
        or not all(isinstance(role, str) and role in WORKSPACE_ROLES for role in roles)
    ):
        raise ValueError(
            "decision_authority requires permitted_recorder_workspace_roles",
        )
    user_ids = definition.get("permitted_recorder_user_ids", [])
    if not isinstance(user_ids, list) or not all(
        isinstance(user_id, str) and user_id for user_id in user_ids
    ):
        raise ValueError("permitted_recorder_user_ids must contain user IDs")
    gate_types = definition.get("decision_gate_types", [])
    if not isinstance(gate_types, list) or not all(
        isinstance(gate_type, str) and gate_type for gate_type in gate_types
    ):
        raise ValueError("decision_gate_types must contain decision gate names")

    for field in (
        "minimum_assigned_approvers",
        "minimum_independent_approvers",
        "quorum",
        "minimum_affirmative_votes",
    ):
        _non_negative_int(definition, field)
    if definition["minimum_independent_approvers"] > definition["minimum_assigned_approvers"]:
        raise ValueError(
            "minimum_independent_approvers cannot exceed minimum_assigned_approvers",
        )
    if definition["minimum_affirmative_votes"] > max(
        definition["quorum"], definition["minimum_assigned_approvers"],
    ):
        raise ValueError(
            "minimum_affirmative_votes exceeds the configured authority population",
        )

    checkpoints = definition.get("required_checkpoints")
    if not isinstance(checkpoints, list):
        raise ValueError("required_checkpoints must be a list")
    seen_codes: set[str] = set()
    total_assignments = 0
    for item in checkpoints:
        if not isinstance(item, dict):
            raise ValueError("Every required checkpoint must be an object")
        code = item.get("code")
        name = item.get("name")
        if not isinstance(code, str) or not code:
            raise ValueError("Every required checkpoint needs a code")
        if code in seen_codes:
            raise ValueError("Decision authority checkpoint codes must be unique")
        seen_codes.add(code)
        if not isinstance(name, str) or not name:
            raise ValueError("Every required checkpoint needs a name")
        minimum_assignments = item.get("minimum_assignments")
        minimum_affirmative = item.get("minimum_affirmative")
        if not isinstance(minimum_assignments, int) or minimum_assignments < 1:
            raise ValueError("minimum_assignments must be a positive integer")
        if (
            not isinstance(minimum_affirmative, int)
            or minimum_affirmative < 0
            or minimum_affirmative > minimum_assignments
        ):
            raise ValueError(
                "minimum_affirmative must be between zero and minimum_assignments",
            )
        if not isinstance(item.get("independent_of_preparer"), bool):
            raise ValueError("independent_of_preparer must be explicit")
        required_role = item.get("required_role")
        if required_role is not None and not isinstance(required_role, str):
            raise ValueError("required_role must be text when supplied")
        total_assignments += minimum_assignments

    if total_assignments < definition["minimum_assigned_approvers"]:
        raise ValueError(
            "Required checkpoints cannot satisfy minimum_assigned_approvers",
        )
    if mode in {"independent_approver", "multi_stage", "committee"} and not checkpoints:
        raise ValueError(f"{mode} requires at least one checkpoint")
    if mode == "independent_approver" and definition["minimum_independent_approvers"] < 1:
        raise ValueError("independent_approver requires an independent approver")
    if mode in {"authorized_principal", "delegated_individual"} and checkpoints:
        # Individual authority can still require advisory checks, but those must be
        # deliberately represented rather than inferred by the platform.
        if definition["minimum_assigned_approvers"] == 0:
            raise ValueError(
                "Individual authority with checkpoints must state the required approver count",
            )
    if mode in {"authorized_principal", "delegated_individual"} and not checkpoints:
        population_requirements = {
            "minimum_assigned_approvers": definition["minimum_assigned_approvers"],
            "minimum_independent_approvers": definition["minimum_independent_approvers"],
            "quorum": definition["quorum"],
            "minimum_affirmative_votes": definition["minimum_affirmative_votes"],
        }
        if any(population_requirements.values()):
            raise ValueError(
                "Individual authority without checkpoints must use zero approval and quorum requirements",
            )
        if definition["finalizer_must_be_approved_checkpoint"]:
            raise ValueError(
                "Individual authority without checkpoints cannot require the finalizer to hold a checkpoint",
            )


async def resolve_decision_authority(
    session: AsyncSession,
    *,
    deal: DealRow,
    decision_gate_type: str,
) -> DecisionAuthorityResolution:
    versions = await active_policy_versions_for_deal(session, deal=deal)
    if not versions:
        return _unconfigured()
    version_by_id = {row.id: row for row in versions}
    rules = list(
        (
            await session.scalars(
                select(FirmPolicyRuleRow)
                .where(
                    FirmPolicyRuleRow.policy_version_id.in_(list(version_by_id)),
                    FirmPolicyRuleRow.rule_type == "decision_authority",
                )
                .order_by(FirmPolicyRuleRow.position, FirmPolicyRuleRow.rule_code)
            )
        ).all()
    )
    applicable = []
    for rule in rules:
        definition = dict(rule.definition or {})
        validate_decision_authority_definition(definition)
        gate_types = definition.get("decision_gate_types") or []
        if not gate_types or decision_gate_type in gate_types:
            applicable.append(rule)
    if not applicable:
        return _unconfigured()
    if len(applicable) > 1:
        raise DecisionAuthorityConflictError(
            "More than one active Decision Authority rule applies to this Deal and gate",
        )
    rule = applicable[0]
    version = version_by_id[rule.policy_version_id]
    definition = dict(rule.definition or {})
    validate_decision_authority_definition(definition)
    return DecisionAuthorityResolution(
        configured=True,
        status="resolved",
        policy_version_id=version.id,
        policy_rule_id=rule.id,
        rule_code=rule.rule_code,
        title=rule.title,
        mode=str(definition["mode"]),
        requirements=definition,
        reason=(
            f"Firm Policy version {version.version} resolved {rule.title} "
            f"for this Deal as {str(definition['mode']).replace('_', ' ')}."
        ),
    )


def validate_checkpoint_assignments(
    *,
    resolution: DecisionAuthorityResolution,
    checkpoints: list[dict[str, Any]],
    preparer_user_id: str,
) -> list[dict[str, Any]]:
    if not resolution.configured:
        raise DecisionAuthorityConflictError(
            "Decision Authority is not configured for this Deal",
        )
    definition = resolution.requirements
    specs = {
        str(item["code"]): dict(item)
        for item in definition.get("required_checkpoints", [])
    }
    specs_by_name = {
        str(item["name"]).casefold(): str(item["code"])
        for item in specs.values()
    }
    normalized: list[dict[str, Any]] = []
    for item in checkpoints:
        checkpoint = dict(item)
        code = str(checkpoint.get("authority_checkpoint_code") or "").strip()
        if not code:
            code = specs_by_name.get(str(checkpoint.get("name") or "").casefold(), "")
        if not code and not definition["allow_additional_checkpoints"]:
            raise DecisionAuthorityConflictError(
                "Every checkpoint must match the resolved Decision Authority policy",
            )
        if code and code not in specs and not definition["allow_additional_checkpoints"]:
            raise DecisionAuthorityConflictError(
                f"Checkpoint {code} is not permitted by the resolved Decision Authority policy",
            )
        checkpoint["authority_checkpoint_code"] = code or None
        spec = specs.get(code)
        if spec is not None:
            checkpoint["name"] = spec["name"]
            checkpoint["required_role"] = spec.get("required_role")
            if (
                spec["independent_of_preparer"]
                and checkpoint.get("assigned_user_id") == preparer_user_id
            ):
                raise DecisionAuthorityConflictError(
                    f"{spec['name']} must be assigned independently of the package preparer",
                )
        normalized.append(checkpoint)

    assigned_user_ids = {
        str(item.get("assigned_user_id") or "") for item in normalized
        if item.get("assigned_user_id")
    }
    independent_user_ids = assigned_user_ids - {preparer_user_id}
    if len(assigned_user_ids) < definition["minimum_assigned_approvers"]:
        raise DecisionAuthorityConflictError(
            "The resolved Decision Authority policy requires more assigned approvers",
        )
    if len(independent_user_ids) < definition["minimum_independent_approvers"]:
        raise DecisionAuthorityConflictError(
            "The resolved Decision Authority policy requires more independent approvers",
        )
    for code, spec in specs.items():
        assigned = [
            item for item in normalized
            if item.get("authority_checkpoint_code") == code
        ]
        if len(assigned) < int(spec["minimum_assignments"]):
            raise DecisionAuthorityConflictError(
                f"{spec['name']} requires {spec['minimum_assignments']} assigned participant(s)",
            )
    return normalized


def validate_final_authority(
    *,
    package: DealDecisionPackageRow,
    checkpoints: list[DealApprovalCheckpointRow],
    recorder_user_id: str,
    recorder_workspace_role: str,
    final_decision: str,
    final_conditions: list[str],
) -> list[str]:
    snapshot = dict(package.authority_snapshot or {})
    if not snapshot.get("configured") or not package.authority_policy_version_id:
        raise DecisionAuthorityConflictError(
            "This package has no resolved Decision Authority policy",
        )
    definition = dict(snapshot.get("requirements") or {})
    validate_decision_authority_definition(definition)
    if recorder_workspace_role not in definition["permitted_recorder_workspace_roles"]:
        raise DecisionAuthorityConflictError(
            "Your workspace role is not permitted to record this Decision",
        )
    permitted_users = set(definition.get("permitted_recorder_user_ids") or [])
    if permitted_users and recorder_user_id not in permitted_users:
        raise DecisionAuthorityConflictError(
            "You are not a named recorder under the resolved Decision Authority policy",
        )
    if (
        not definition["allow_preparer_to_record"]
        and recorder_user_id == package.submitted_by_user_id
    ):
        raise DecisionAuthorityConflictError(
            "The package preparer may not record the final Decision under this policy",
        )

    if definition["all_assigned_must_decide"] and any(
        row.status == "pending" for row in checkpoints
    ):
        raise DecisionAuthorityConflictError(
            "Every assigned authority checkpoint must be completed",
        )
    counted_for_quorum = [
        row for row in checkpoints
        if row.status in {"approved", "declined", "conditional"}
        or (
            row.status == "abstained"
            and definition["abstentions_count_for_quorum"]
        )
    ]
    if len(counted_for_quorum) < definition["quorum"]:
        raise DecisionAuthorityConflictError(
            "The resolved Decision Authority quorum has not been met",
        )
    affirmative = [row for row in checkpoints if row.status in AFFIRMATIVE_DECISIONS]
    if final_decision in {"approved", "conditional"} and (
        len(affirmative) < definition["minimum_affirmative_votes"]
    ):
        raise DecisionAuthorityConflictError(
            "The required affirmative Decision Authority votes have not been recorded",
        )
    if (
        definition["decline_is_veto"]
        and any(row.status == "declined" for row in checkpoints)
        and final_decision != "declined"
    ):
        raise DecisionAuthorityConflictError(
            "A declined authority checkpoint vetoes a non-declined final Decision",
        )

    specs = {
        str(item["code"]): dict(item)
        for item in definition.get("required_checkpoints", [])
    }
    for code, spec in specs.items():
        rows = [row for row in checkpoints if row.authority_checkpoint_code == code]
        if len(rows) < int(spec["minimum_assignments"]):
            raise DecisionAuthorityConflictError(
                f"{spec['name']} does not have enough assigned participants",
            )
        approvals = [row for row in rows if row.status in AFFIRMATIVE_DECISIONS]
        if final_decision in {"approved", "conditional"} and (
            len(approvals) < int(spec["minimum_affirmative"])
        ):
            raise DecisionAuthorityConflictError(
                f"{spec['name']} has not reached its required affirmative vote",
            )
    if definition["finalizer_must_be_approved_checkpoint"] and not any(
        row.assigned_user_id == recorder_user_id
        and row.status in AFFIRMATIVE_DECISIONS
        for row in checkpoints
    ):
        raise DecisionAuthorityConflictError(
            "The Decision recorder must hold an approved authority checkpoint",
        )

    required_conditions = {
        condition
        for row in checkpoints if row.status == "conditional"
        for condition in (row.conditions or [])
    }
    if (
        final_decision in {"approved", "conditional"}
        and definition["conditional_votes_require_final_conditions"]
        and not required_conditions.issubset(set(final_conditions))
    ):
        raise DecisionAuthorityConflictError(
            "The final Decision must carry every authority checkpoint condition",
        )
    participants = [
        str(row.decided_by_user_id or row.assigned_user_id)
        for row in checkpoints
        if row.status != "recused" and (row.decided_by_user_id or row.assigned_user_id)
    ]
    if not participants and resolution_mode(snapshot) in {
        "authorized_principal", "delegated_individual",
    }:
        participants = [recorder_user_id]
    return list(dict.fromkeys(participants))


def resolution_mode(snapshot: dict[str, Any]) -> str | None:
    mode = snapshot.get("mode")
    return str(mode) if mode is not None else None


def _unconfigured() -> DecisionAuthorityResolution:
    return DecisionAuthorityResolution(
        configured=False,
        status="unconfigured",
        policy_version_id=None,
        policy_rule_id=None,
        rule_code=None,
        title="Decision Authority not configured",
        mode=None,
        requirements={},
        reason=(
            "No active Decision Authority rule applies to this Deal. "
            "Cyrenza will not invent an approval path."
        ),
    )


def _required_bool(definition: dict[str, Any], field: str) -> None:
    if not isinstance(definition.get(field), bool):
        raise ValueError(f"decision_authority requires explicit {field}")


def _non_negative_int(definition: dict[str, Any], field: str) -> None:
    value = definition.get(field)
    if not isinstance(value, int) or value < 0:
        raise ValueError(f"decision_authority requires non-negative {field}")


__all__ = [
    "AFFIRMATIVE_DECISIONS",
    "AUTHORITY_MODES",
    "CHECKPOINT_DECISIONS",
    "DecisionAuthorityConflictError",
    "DecisionAuthorityResolution",
    "resolve_decision_authority",
    "validate_checkpoint_assignments",
    "validate_decision_authority_definition",
    "validate_final_authority",
]
