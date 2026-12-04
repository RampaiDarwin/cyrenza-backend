"""Firm Policy administration and Deal-level deterministic evaluation APIs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import (
    list_firm_workspace_ids,
    list_user_visible_workspace_ids,
    require_workspace_member,
)
from cyrenza.cre.firm_policy import (
    FirmPolicyConflictError,
    activate_policy_version,
    decide_policy_exception,
    evaluate_active_policies,
    get_firm_standard_row,
    list_firm_standard_rows,
    request_policy_exception,
    validate_rule_definition,
)
from cyrenza.cre.standard_candidates import (
    StandardCandidateConflictError,
    create_standard_candidate,
    decide_standard_candidate,
    promote_standard_candidate,
)
from cyrenza.models import (
    DealDecisionPackageRow,
    DealPolicyEvaluationRow,
    DealPolicyExceptionRow,
    DealUnderwritingRunRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    FirmStandardCandidateRow,
    ProductionDeliverableVersionRow,
    WorkspaceRow,
)
from cyrenza.security.deal_access import require_deal_access

router = APIRouter(tags=["cre-firm-policy"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PolicySetCreate(_StrictModel):
    name: str = Field(..., min_length=3, max_length=255)
    description: str | None = Field(None, max_length=4000)


class PolicyVersionCreate(_StrictModel):
    scope: dict[str, Any] = Field(default_factory=dict)
    change_summary: str = Field(..., min_length=3, max_length=4000)


class PolicyRuleCreate(_StrictModel):
    rule_code: str = Field(..., min_length=2, max_length=80, pattern="^[A-Za-z0-9_-]+$")
    category: str = Field(..., min_length=2, max_length=64)
    rule_type: Literal[
        "required_evidence",
        "threshold",
        "required_scenario",
        "prohibited_condition",
        "escalation_trigger",
        "required_approval",
        "decision_authority",
    ]
    severity: Literal["information", "warning", "blocking"]
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=3, max_length=10000)
    definition: dict[str, Any]
    failure_message: str = Field(..., min_length=3, max_length=4000)
    exception_permitted: bool = False
    required_approval_role: str | None = Field(None, max_length=80)
    position: int = Field(0, ge=0, le=10000)

    @model_validator(mode="after")
    def valid_definition(self):
        validate_rule_definition(self.rule_type, self.definition)
        if self.exception_permitted and not self.required_approval_role:
            raise ValueError("Exception-permitted rules require an approval role")
        return self


class PolicyVersionPatch(_StrictModel):
    scope: dict[str, Any] | None = None
    change_summary: str | None = Field(None, min_length=3, max_length=4000)


class PolicyRulePatch(_StrictModel):
    category: str | None = Field(None, min_length=2, max_length=64)
    rule_type: (
        Literal[
            "required_evidence",
            "threshold",
            "required_scenario",
            "prohibited_condition",
            "escalation_trigger",
            "required_approval",
            "decision_authority",
        ]
        | None
    ) = None
    severity: Literal["information", "warning", "blocking"] | None = None
    title: str | None = Field(None, min_length=3, max_length=255)
    description: str | None = Field(None, min_length=3, max_length=10000)
    definition: dict[str, Any] | None = None
    failure_message: str | None = Field(None, min_length=3, max_length=4000)
    exception_permitted: bool | None = None
    required_approval_role: str | None = Field(None, max_length=80)
    position: int | None = Field(None, ge=0, le=10000)


class PolicyRetire(_StrictModel):
    reason: str = Field(..., min_length=3, max_length=4000)
    effective_to: datetime | None = None


class PolicyActivate(_StrictModel):
    effective_from: datetime | None = None


class DealPolicyEvaluationCreate(_StrictModel):
    underwriting_run_id: str | None = Field(None, max_length=36)
    decision_package_id: str | None = Field(None, max_length=36)
    deliverable_version_id: str | None = Field(None, max_length=36)


class PolicyExceptionCreate(_StrictModel):
    policy_rule_id: str = Field(..., min_length=1, max_length=36)
    rationale: str = Field(..., min_length=10, max_length=10000)


class PolicyExceptionDecision(_StrictModel):
    decision: Literal["approved", "declined"]
    note: str = Field(..., min_length=3, max_length=10000)


class StandardCandidateRuleInput(_StrictModel):
    rule_code: str = Field(..., min_length=2, max_length=80, pattern="^[A-Za-z0-9_-]+$")
    category: str = Field(..., min_length=2, max_length=64)
    rule_type: Literal[
        "required_evidence",
        "threshold",
        "required_scenario",
        "prohibited_condition",
        "escalation_trigger",
        "required_approval",
    ]
    severity: Literal["information", "warning", "blocking"]
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=3, max_length=10000)
    definition: dict[str, Any]
    failure_message: str = Field(..., min_length=3, max_length=4000)
    exception_permitted: bool = False
    required_approval_role: str | None = Field(None, max_length=80)
    position: int = Field(0, ge=0, le=10000)

    @model_validator(mode="after")
    def valid_definition(self):
        validate_rule_definition(self.rule_type, self.definition)
        if self.exception_permitted and not self.required_approval_role:
            raise ValueError("Exception-permitted rules require an approval role")
        return self


class StandardCandidateCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    source_type: Literal[
        "deal_precedent",
        "underwriting_precedent",
        "outcome",
        "production_learning",
    ]
    source_object_id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=3, max_length=255)
    rationale: str = Field(..., min_length=10, max_length=10000)
    proposed_scope: dict[str, Any] = Field(default_factory=dict)
    proposed_rule: StandardCandidateRuleInput


class StandardCandidateDecision(_StrictModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(..., min_length=3, max_length=10000)


class StandardCandidatePromotion(_StrictModel):
    policy_set_id: str = Field(..., min_length=1, max_length=36)
    change_summary: str = Field(..., min_length=10, max_length=4000)


class PolicySetResponse(BaseModel):
    policy_set_id: str
    workspace_id: str
    name: str
    description: str | None
    status: str
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class PolicyVersionResponse(BaseModel):
    policy_version_id: str
    policy_set_id: str
    version: int
    status: str
    scope: dict[str, Any]
    effective_from: datetime | None
    effective_to: datetime | None
    change_summary: str | None
    activated_by_user_id: str | None
    activated_at: datetime | None
    created_at: datetime


class PolicyRuleResponse(BaseModel):
    policy_rule_id: str
    policy_version_id: str
    rule_code: str
    category: str
    rule_type: str
    severity: str
    title: str
    description: str
    definition: dict[str, Any]
    failure_message: str
    exception_permitted: bool
    required_approval_role: str | None
    position: int


class PolicyVersionDetailResponse(BaseModel):
    version: PolicyVersionResponse
    rules: list[PolicyRuleResponse]


class PolicyVersionComparisonResponse(BaseModel):
    from_version: PolicyVersionResponse
    to_version: PolicyVersionResponse
    scope_changed: bool
    added_rules: list[PolicyRuleResponse]
    removed_rules: list[PolicyRuleResponse]
    changed_rules: list[dict[str, Any]]


class FirmStandardSummaryResponse(BaseModel):
    policy_set_id: str
    policy_version_id: str
    workspace_id: str
    workspace_name: str
    name: str
    description: str | None = None
    version: int
    status: str
    scope: dict[str, Any]
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    change_summary: str | None = None
    rule_count: int
    authority_rule_count: int
    activated_by_user_id: str | None = None
    activated_at: datetime | None = None


class FirmStandardApplicabilityResponse(BaseModel):
    deal_types: list[str] = Field(default_factory=list)
    asset_classes: list[str] = Field(default_factory=list)
    jurisdictions: list[str] = Field(default_factory=list)
    firm_wide: bool = False


class FirmStandardExpectationResponse(BaseModel):
    title: str
    guidance: str
    importance: Literal["required", "attention", "guidance"]
    how_cyrenza_applies: str
    exception_permitted: bool = False
    authority_role: str | None = None


class FirmStandardPublicationResponse(BaseModel):
    title: str
    introduction: str
    applicability: FirmStandardApplicabilityResponse
    expectations: list[FirmStandardExpectationResponse]
    application_note: str
    version_note: str | None = None


class FirmStandardDetailResponse(FirmStandardSummaryResponse):
    publication: FirmStandardPublicationResponse
    rules: list[PolicyRuleResponse]


class FirmStandardListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    standards: list[FirmStandardSummaryResponse]


class StandardCandidateResponse(BaseModel):
    candidate_id: str
    workspace_id: str
    deal_id: str | None
    source_type: str
    source_object_id: str
    source_snapshot: dict[str, Any]
    title: str
    rationale: str
    proposed_scope: dict[str, Any]
    proposed_rule: dict[str, Any]
    status: str
    created_by_user_id: str
    reviewed_by_user_id: str | None
    review_note: str | None
    reviewed_at: datetime | None
    promoted_policy_set_id: str | None
    promoted_policy_version_id: str | None
    promoted_policy_rule_id: str | None
    promoted_by_user_id: str | None
    promoted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StandardCandidateEnvelope(BaseModel):
    candidate: StandardCandidateResponse


class StandardCandidateListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    candidates: list[StandardCandidateResponse]


class StandardCandidatePromotionResponse(BaseModel):
    candidate: StandardCandidateResponse
    draft_version: PolicyVersionResponse
    proposed_rule: PolicyRuleResponse


class PolicyEvaluationResponse(BaseModel):
    policy_evaluation_id: str
    deal_id: str
    policy_version_id: str
    underwriting_run_id: str | None
    decision_package_id: str | None
    deliverable_version_id: str | None
    status: str
    context_snapshot: dict[str, Any]
    results: list[dict[str, Any]]
    evaluated_by: str
    evaluated_at: datetime


class PolicyExceptionResponse(BaseModel):
    policy_exception_id: str
    policy_evaluation_id: str
    policy_rule_id: str
    status: str
    rationale: str
    requested_by_user_id: str
    decided_by_user_id: str | None
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime


@router.get(
    "/firm-intelligence/standards",
    response_model=FirmStandardListResponse,
)
async def list_firm_standards(
    workspace_id: str | None = Query(None, max_length=36),
    status: Literal["active", "retired"] = Query("active"),
    deal_type: str | None = Query(None, max_length=40),
    asset_class: str | None = Query(None, max_length=40),
    scope_kind: Literal["firm_wide", "deal_type", "asset_class", "jurisdiction"] | None = Query(None),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    policy_set_id: str | None = Query(None, max_length=36),
    rule_category: str | None = Query(None, max_length=64),
    rule_type: str | None = Query(None, max_length=40),
    severity: Literal["information", "warning", "blocking"] | None = Query(None),
    required_authority: str | None = Query(None, max_length=80),
    effective_from: datetime | None = Query(None),
    effective_to: datetime | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=120),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    visible_ids = await list_firm_workspace_ids(
        tenant_id=auth.tenant_id,
        session=session,
    )
    if workspace_id:
        await require_workspace_member(workspace_id, auth, session)
        visible_ids = [workspace_id]
    if not visible_ids:
        return {
            "count": 0,
            "total": 0,
            "offset": offset,
            "limit": limit,
            "has_more": False,
            "standards": [],
        }
    rows = await list_firm_standard_rows(
        session,
        tenant_id=auth.tenant_id,
        workspace_ids=visible_ids,
        status=status,
        query=q,
    )
    country = country_code.upper() if country_code else None
    rows = [
        row
        for row in rows
        if _standard_scope_matches(
            row[0].scope or {},
            deal_type=deal_type,
            asset_class=asset_class,
            country_code=country,
        )
    ]
    if scope_kind:
        rows = [row for row in rows if _standard_scope_kind(row[0].scope or {}) == scope_kind]
    if policy_set_id:
        rows = [row for row in rows if row[1].id == policy_set_id]
    if effective_from:
        rows = [row for row in rows if row[0].effective_from is not None and row[0].effective_from >= effective_from]
    if effective_to:
        rows = [row for row in rows if row[0].effective_to is None or row[0].effective_to <= effective_to]
    if any((rule_category, rule_type, severity, required_authority)):
        version_ids = [row[0].id for row in rows]
        rule_query = select(FirmPolicyRuleRow).where(
            FirmPolicyRuleRow.policy_version_id.in_(version_ids),
        )
        if rule_category:
            rule_query = rule_query.where(FirmPolicyRuleRow.category == rule_category)
        if rule_type:
            rule_query = rule_query.where(FirmPolicyRuleRow.rule_type == rule_type)
        if severity:
            rule_query = rule_query.where(FirmPolicyRuleRow.severity == severity)
        if required_authority:
            rule_query = rule_query.where(
                FirmPolicyRuleRow.required_approval_role == required_authority,
            )
        matching_version_ids = (
            set(
                (
                    await session.scalars(
                        rule_query.with_only_columns(FirmPolicyRuleRow.policy_version_id),
                    )
                ).all()
            )
            if version_ids
            else set()
        )
        rows = [row for row in rows if row[0].id in matching_version_ids]
    total = len(rows)
    page = rows[offset : offset + limit]
    counts = await _standard_rule_counts(
        session,
        [version.id for version, _policy_set, _workspace in page],
    )
    return {
        "count": len(page),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(page) < total,
        "standards": [
            _serialize_standard(version, policy_set, workspace, counts) for version, policy_set, workspace in page
        ],
    }


@router.get(
    "/firm-intelligence/standards/{policy_version_id}",
    response_model=FirmStandardDetailResponse,
)
async def get_firm_standard(
    policy_version_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await get_firm_standard_row(
        session,
        tenant_id=auth.tenant_id,
        policy_version_id=policy_version_id,
    )
    if row is None:
        raise HTTPException(404, "Firm Standard not found")
    version, policy_set, workspace = row
    rules = await _rules(session, version.id)
    counts = {
        version.id: {
            "total": len(rules),
            "authority": sum(rule.rule_type == "decision_authority" for rule in rules),
        }
    }
    return {
        **_serialize_standard(version, policy_set, workspace, counts),
        "publication": _compose_standard_publication(
            version=version,
            policy_set=policy_set,
            rules=rules,
        ),
        "rules": [_serialize_rule(rule) for rule in rules],
    }


@router.post(
    "/firm-intelligence/standard-candidates",
    status_code=201,
    response_model=StandardCandidateEnvelope,
)
async def propose_firm_standard_candidate(
    body: StandardCandidateCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(
        body.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    try:
        row = await create_standard_candidate(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            source_type=body.source_type,
            source_object_id=body.source_object_id,
            title=body.title,
            rationale=body.rationale,
            proposed_scope=body.proposed_scope,
            proposed_rule=body.proposed_rule.model_dump(),
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    return {"candidate": _serialize_candidate(row)}


@router.get(
    "/firm-intelligence/standard-candidates",
    response_model=StandardCandidateListResponse,
)
async def list_firm_standard_candidates(
    workspace_id: str | None = Query(None, max_length=36),
    status: Literal[
        "proposed",
        "approved",
        "rejected",
        "promoted",
        "withdrawn",
    ]
    | None = Query(None),
    source_type: Literal[
        "deal_precedent",
        "underwriting_precedent",
        "outcome",
        "production_learning",
    ]
    | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    visible_ids = await _visible_workspace_ids(auth, session)
    if workspace_id:
        await require_workspace_member(workspace_id, auth, session)
        visible_ids = [workspace_id]
    if not visible_ids:
        return {
            "count": 0,
            "total": 0,
            "offset": offset,
            "limit": limit,
            "has_more": False,
            "candidates": [],
        }
    query = select(FirmStandardCandidateRow).where(
        FirmStandardCandidateRow.tenant_id == auth.tenant_id,
        FirmStandardCandidateRow.workspace_id.in_(visible_ids),
    )
    if status:
        query = query.where(FirmStandardCandidateRow.status == status)
    if source_type:
        query = query.where(FirmStandardCandidateRow.source_type == source_type)
    total = int(
        await session.scalar(
            select(func.count()).select_from(
                query.order_by(None).subquery(),
            )
        )
        or 0
    )
    rows = list(
        (
            await session.scalars(
                query.order_by(FirmStandardCandidateRow.updated_at.desc()).offset(offset).limit(limit)
            )
        ).all()
    )
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "candidates": [_serialize_candidate(row) for row in rows],
    }


@router.get(
    "/firm-intelligence/standard-candidates/{candidate_id}",
    response_model=StandardCandidateEnvelope,
)
async def get_firm_standard_candidate(
    candidate_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_candidate(candidate_id, auth, session)
    await require_workspace_member(row.workspace_id, auth, session)
    return {"candidate": _serialize_candidate(row)}


@router.post(
    "/firm-intelligence/standard-candidates/{candidate_id}/decision",
    response_model=StandardCandidateEnvelope,
)
async def review_firm_standard_candidate(
    candidate_id: str,
    body: StandardCandidateDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_candidate(candidate_id, auth, session)
    await require_workspace_member(row.workspace_id, auth, session, min_role="admin")
    try:
        await decide_standard_candidate(
            session,
            candidate=row,
            user_id=auth.user_id,
            decision=body.decision,
            note=body.note,
        )
    except StandardCandidateConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"candidate": _serialize_candidate(row)}


@router.post(
    "/firm-intelligence/standard-candidates/{candidate_id}/promote",
    response_model=StandardCandidatePromotionResponse,
)
async def promote_firm_standard_candidate(
    candidate_id: str,
    body: StandardCandidatePromotion = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_candidate(candidate_id, auth, session)
    await require_workspace_member(row.workspace_id, auth, session, min_role="admin")
    policy_set = await session.get(FirmPolicySetRow, body.policy_set_id)
    if policy_set is None or policy_set.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Target Firm Standard not found")
    await require_workspace_member(
        policy_set.workspace_id,
        auth,
        session,
        min_role="admin",
    )
    try:
        version, rule = await promote_standard_candidate(
            session,
            candidate=row,
            policy_set=policy_set,
            user_id=auth.user_id,
            change_summary=body.change_summary,
        )
    except StandardCandidateConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    await session.refresh(version)
    await session.refresh(rule)
    return {
        "candidate": _serialize_candidate(row),
        "draft_version": _serialize_version(version),
        "proposed_rule": _serialize_rule(rule),
    }


@router.post(
    "/workspaces/{workspace_id}/firm-policy-sets",
    status_code=201,
    response_model=PolicySetResponse,
    include_in_schema=False,
)
async def create_policy_set(
    workspace_id: str,
    body: PolicySetCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    existing = await session.scalar(
        select(FirmPolicySetRow).where(
            FirmPolicySetRow.tenant_id == auth.tenant_id,
            func.lower(FirmPolicySetRow.name) == body.name.lower(),
        )
    )
    if existing:
        raise HTTPException(409, "A Firm Standard already uses this name")
    row = FirmPolicySetRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        name=body.name,
        description=body.description,
        status="active",
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_set(row)


@router.get(
    "/workspaces/{workspace_id}/firm-policy-sets",
    response_model=list[PolicySetResponse],
    include_in_schema=False,
)
async def list_policy_sets(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(FirmPolicySetRow)
                .where(
                    FirmPolicySetRow.tenant_id == auth.tenant_id,
                    FirmPolicySetRow.workspace_id == workspace_id,
                )
                .order_by(FirmPolicySetRow.name)
            )
        ).all()
    )
    return [_serialize_set(row) for row in rows]


@router.post(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions",
    status_code=201,
    response_model=PolicyVersionResponse,
    include_in_schema=False,
)
async def create_policy_version(
    workspace_id: str,
    policy_set_id: str,
    body: PolicyVersionCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    highest = int(
        await session.scalar(
            select(func.max(FirmPolicyVersionRow.version)).where(FirmPolicyVersionRow.policy_set_id == policy_set.id)
        )
        or 0
    )
    row = FirmPolicyVersionRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        policy_set_id=policy_set.id,
        version=highest + 1,
        status="draft",
        scope=body.scope,
        change_summary=body.change_summary,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_version(row)


@router.get(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions",
    response_model=list[PolicyVersionResponse],
    include_in_schema=False,
)
async def list_policy_versions(
    workspace_id: str,
    policy_set_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return every immutable version so administrators can inspect policy history."""

    await require_workspace_member(workspace_id, auth, session)
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(FirmPolicyVersionRow)
                .where(
                    FirmPolicyVersionRow.tenant_id == auth.tenant_id,
                    FirmPolicyVersionRow.workspace_id == workspace_id,
                    FirmPolicyVersionRow.policy_set_id == policy_set.id,
                )
                .order_by(FirmPolicyVersionRow.version.desc())
            )
        ).all()
    )
    return [_serialize_version(row) for row in rows]


@router.post(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/rules",
    status_code=201,
    response_model=PolicyRuleResponse,
    include_in_schema=False,
)
async def create_policy_rule(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    body: PolicyRuleCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    if version.status != "draft":
        raise HTTPException(409, "Activated policy versions are immutable")
    duplicate = await session.scalar(
        select(FirmPolicyRuleRow).where(
            FirmPolicyRuleRow.policy_version_id == version.id,
            FirmPolicyRuleRow.rule_code == body.rule_code,
        )
    )
    if duplicate:
        raise HTTPException(409, "rule_code must be unique within a policy version")
    row = FirmPolicyRuleRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        policy_version_id=version.id,
        **body.model_dump(),
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_rule(row)


@router.patch(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}",
    response_model=PolicyVersionResponse,
    include_in_schema=False,
)
async def edit_policy_version_draft(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    body: PolicyVersionPatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    if version.status != "draft":
        raise HTTPException(409, "Activated and retired Firm Standard versions are immutable")
    changes = body.model_dump(exclude_unset=True)
    for field_name, value in changes.items():
        setattr(version, field_name, value)
    await session.commit()
    await session.refresh(version)
    return _serialize_version(version)


@router.patch(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/rules/{rule_id}",
    response_model=PolicyRuleResponse,
    include_in_schema=False,
)
async def edit_policy_rule_draft(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    rule_id: str,
    body: PolicyRulePatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    if version.status != "draft":
        raise HTTPException(409, "Activated and retired Firm Standard versions are immutable")
    rule = await session.get(FirmPolicyRuleRow, rule_id)
    if rule is None or rule.tenant_id != auth.tenant_id or rule.policy_version_id != version.id:
        raise HTTPException(404, "Firm Standard rule not found")
    changes = body.model_dump(exclude_unset=True)
    prospective = {
        "rule_type": changes.get("rule_type", rule.rule_type),
        "definition": changes.get("definition", rule.definition or {}),
        "exception_permitted": changes.get(
            "exception_permitted",
            rule.exception_permitted,
        ),
        "required_approval_role": changes.get(
            "required_approval_role",
            rule.required_approval_role,
        ),
    }
    try:
        validate_rule_definition(
            prospective["rule_type"],
            prospective["definition"],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if prospective["exception_permitted"] and not prospective["required_approval_role"]:
        raise HTTPException(
            422,
            "Exception-permitted rules require an approval role",
        )
    for field_name, value in changes.items():
        setattr(rule, field_name, value)
    await session.commit()
    await session.refresh(rule)
    return _serialize_rule(rule)


@router.delete(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/rules/{rule_id}",
    status_code=204,
    include_in_schema=False,
)
async def remove_policy_rule_from_draft(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    rule_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    if version.status != "draft":
        raise HTTPException(409, "Activated and retired Firm Standard versions are immutable")
    rule = await session.get(FirmPolicyRuleRow, rule_id)
    if rule is None or rule.tenant_id != auth.tenant_id or rule.policy_version_id != version.id:
        raise HTTPException(404, "Firm Standard rule not found")
    await session.delete(rule)
    await session.commit()


@router.get(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{from_version_id}/compare/{to_version_id}",
    response_model=PolicyVersionComparisonResponse,
    include_in_schema=False,
)
async def compare_policy_versions(
    workspace_id: str,
    policy_set_id: str,
    from_version_id: str,
    to_version_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    left = await _load_version(from_version_id, policy_set, auth, session)
    right = await _load_version(to_version_id, policy_set, auth, session)
    left_rules = {row.rule_code: row for row in await _rules(session, left.id)}
    right_rules = {row.rule_code: row for row in await _rules(session, right.id)}
    added = [right_rules[key] for key in sorted(right_rules.keys() - left_rules.keys())]
    removed = [left_rules[key] for key in sorted(left_rules.keys() - right_rules.keys())]
    changed = []
    for key in sorted(left_rules.keys() & right_rules.keys()):
        left_snapshot = _serialize_rule(left_rules[key])
        right_snapshot = _serialize_rule(right_rules[key])
        comparable_left = {k: v for k, v in left_snapshot.items() if k not in {"policy_rule_id", "policy_version_id"}}
        comparable_right = {k: v for k, v in right_snapshot.items() if k not in {"policy_rule_id", "policy_version_id"}}
        if comparable_left != comparable_right:
            changed.append(
                {
                    "rule_code": key,
                    "from_rule": left_snapshot,
                    "to_rule": right_snapshot,
                    "changed_fields": sorted(
                        {
                            field
                            for field in comparable_left.keys() | comparable_right.keys()
                            if comparable_left.get(field) != comparable_right.get(field)
                        }
                    ),
                }
            )
    return {
        "from_version": _serialize_version(left),
        "to_version": _serialize_version(right),
        "scope_changed": (left.scope or {}) != (right.scope or {}),
        "added_rules": [_serialize_rule(row) for row in added],
        "removed_rules": [_serialize_rule(row) for row in removed],
        "changed_rules": changed,
    }


@router.post(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/retire",
    response_model=PolicyVersionResponse,
    include_in_schema=False,
)
async def retire_policy_version(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    body: PolicyRetire = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    if version.status != "active":
        raise HTTPException(409, "Only an active Firm Standard version can be retired")
    version.status = "retired"
    version.effective_to = body.effective_to or datetime.now(UTC)
    version.change_summary = (
        f"{version.change_summary}\nRetired: {body.reason}" if version.change_summary else f"Retired: {body.reason}"
    )
    await session.commit()
    await session.refresh(version)
    return _serialize_version(version)


@router.post(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}/activate",
    response_model=PolicyVersionDetailResponse,
    include_in_schema=False,
)
async def activate_policy(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    body: PolicyActivate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    try:
        await activate_policy_version(
            session,
            version=version,
            user_id=auth.user_id,
            effective_from=body.effective_from,
        )
    except FirmPolicyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(version)
    rules = await _rules(session, version.id)
    return {"version": _serialize_version(version), "rules": [_serialize_rule(r) for r in rules]}


@router.get(
    "/workspaces/{workspace_id}/firm-policy-sets/{policy_set_id}/versions/{version_id}",
    response_model=PolicyVersionDetailResponse,
    include_in_schema=False,
)
async def get_policy_version(
    workspace_id: str,
    policy_set_id: str,
    version_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session)
    policy_set = await _load_set(policy_set_id, workspace_id, auth, session)
    version = await _load_version(version_id, policy_set, auth, session)
    rules = await _rules(session, version.id)
    return {"version": _serialize_version(version), "rules": [_serialize_rule(r) for r in rules]}


@router.post(
    "/deals/{deal_id}/policy-evaluations",
    status_code=201,
    response_model=list[PolicyEvaluationResponse],
    include_in_schema=False,
)
async def evaluate_deal_policy(
    deal_id: str,
    body: DealPolicyEvaluationCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    run = await _optional_deal_object(
        DealUnderwritingRunRow, body.underwriting_run_id, deal, auth, session, "Underwriting run"
    )
    package = await _optional_deal_object(
        DealDecisionPackageRow, body.decision_package_id, deal, auth, session, "Decision package"
    )
    if body.deliverable_version_id:
        deliverable_version = await session.get(ProductionDeliverableVersionRow, body.deliverable_version_id)
        if (
            deliverable_version is None
            or deliverable_version.tenant_id != auth.tenant_id
            or deliverable_version.workspace_id != deal.workspace_id
        ):
            raise HTTPException(404, "Deliverable version not found")
    rows = await evaluate_active_policies(
        session,
        deal=deal,
        user_id=auth.user_id,
        underwriting_run=run,
        decision_package=package,
        deliverable_version_id=body.deliverable_version_id,
    )
    await session.commit()
    return [_serialize_evaluation(row) for row in rows]


@router.get(
    "/deals/{deal_id}/policy-evaluations",
    response_model=list[PolicyEvaluationResponse],
    include_in_schema=False,
)
async def list_deal_policy_evaluations(
    deal_id: str,
    underwriting_run_id: str | None = Query(None, max_length=36),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    query = select(DealPolicyEvaluationRow).where(
        DealPolicyEvaluationRow.tenant_id == auth.tenant_id,
        DealPolicyEvaluationRow.deal_id == deal.id,
    )
    if underwriting_run_id:
        query = query.where(DealPolicyEvaluationRow.underwriting_run_id == underwriting_run_id)
    rows = list((await session.scalars(query.order_by(DealPolicyEvaluationRow.evaluated_at.desc()).limit(200))).all())
    return [_serialize_evaluation(row) for row in rows]


@router.post(
    "/deals/{deal_id}/policy-evaluations/{evaluation_id}/exceptions",
    status_code=201,
    response_model=PolicyExceptionResponse,
    include_in_schema=False,
)
async def request_exception(
    deal_id: str,
    evaluation_id: str,
    body: PolicyExceptionCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    evaluation = await _load_evaluation(evaluation_id, deal, auth, session)
    rule = await session.get(FirmPolicyRuleRow, body.policy_rule_id)
    if rule is None or rule.tenant_id != auth.tenant_id or rule.policy_version_id != evaluation.policy_version_id:
        raise HTTPException(404, "Policy rule not found")
    try:
        row = await request_policy_exception(
            session,
            evaluation=evaluation,
            rule=rule,
            user_id=auth.user_id,
            rationale=body.rationale,
        )
    except FirmPolicyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_exception(row)


@router.get(
    "/deals/{deal_id}/policy-evaluations/{evaluation_id}/exceptions",
    response_model=list[PolicyExceptionResponse],
    include_in_schema=False,
)
async def list_policy_exceptions(
    deal_id: str,
    evaluation_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Expose the durable exception register for one deterministic evaluation."""

    deal = await _load_deal(deal_id, auth, session)
    evaluation = await _load_evaluation(evaluation_id, deal, auth, session)
    rows = list(
        (
            await session.scalars(
                select(DealPolicyExceptionRow)
                .where(
                    DealPolicyExceptionRow.tenant_id == auth.tenant_id,
                    DealPolicyExceptionRow.policy_evaluation_id == evaluation.id,
                )
                .order_by(DealPolicyExceptionRow.created_at.desc())
            )
        ).all()
    )
    return [_serialize_exception(row) for row in rows]


@router.post(
    "/deals/{deal_id}/policy-evaluations/{evaluation_id}/exceptions/{exception_id}/decision",
    response_model=PolicyExceptionResponse,
    include_in_schema=False,
)
async def decide_exception(
    deal_id: str,
    evaluation_id: str,
    exception_id: str,
    body: PolicyExceptionDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session, min_role="admin")
    evaluation = await _load_evaluation(evaluation_id, deal, auth, session)
    row = await session.get(DealPolicyExceptionRow, exception_id)
    if row is None or row.tenant_id != auth.tenant_id or row.policy_evaluation_id != evaluation.id:
        raise HTTPException(404, "Policy exception not found")
    try:
        await decide_policy_exception(
            session,
            exception=row,
            evaluation=evaluation,
            user_id=auth.user_id,
            decision=body.decision,
            note=body.note,
        )
    except FirmPolicyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_exception(row)


async def _load_deal(deal_id, auth, session, *, min_role="viewer"):
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role=min_role,
    )


async def _load_candidate(candidate_id, auth, session):
    row = await session.get(FirmStandardCandidateRow, candidate_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Firm Standard candidate not found")
    return row


async def _load_set(policy_set_id, workspace_id, auth, session):
    row = await session.get(FirmPolicySetRow, policy_set_id)
    if row is None or row.tenant_id != auth.tenant_id or row.workspace_id != workspace_id:
        raise HTTPException(404, "Firm Policy set not found")
    return row


async def _load_version(version_id, policy_set, auth, session):
    row = await session.get(FirmPolicyVersionRow, version_id)
    if row is None or row.tenant_id != auth.tenant_id or row.policy_set_id != policy_set.id:
        raise HTTPException(404, "Firm Policy version not found")
    return row


async def _load_evaluation(evaluation_id, deal, auth, session):
    row = await session.get(DealPolicyEvaluationRow, evaluation_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Policy evaluation not found")
    return row


async def _optional_deal_object(model, object_id, deal, auth, session, label):
    if object_id is None:
        return None
    row = await session.get(model, object_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, f"{label} not found")
    return row


async def _rules(session, version_id):
    return list(
        (
            await session.scalars(
                select(FirmPolicyRuleRow)
                .where(FirmPolicyRuleRow.policy_version_id == version_id)
                .order_by(FirmPolicyRuleRow.position, FirmPolicyRuleRow.rule_code)
            )
        ).all()
    )


async def _visible_workspace_ids(auth, session) -> list[str]:
    if auth.role in {"owner", "admin", "super_admin"}:
        return list(
            (
                await session.scalars(
                    select(WorkspaceRow.id).where(
                        WorkspaceRow.tenant_id == auth.tenant_id,
                    )
                )
            ).all()
        )
    return await list_user_visible_workspace_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        session=session,
    )


def _standard_scope_matches(
    scope: dict[str, Any],
    *,
    deal_type: str | None,
    asset_class: str | None,
    country_code: str | None,
) -> bool:
    filters = {
        "deal_types": deal_type,
        "asset_classes": asset_class,
        "countries": country_code,
    }
    return all(value is None or not scope.get(key) or value in scope[key] for key, value in filters.items())


def _standard_scope_kind(scope: dict[str, Any]) -> str:
    if scope.get("countries") or scope.get("jurisdictions"):
        return "jurisdiction"
    if scope.get("asset_classes"):
        return "asset_class"
    if scope.get("deal_types"):
        return "deal_type"
    return "firm_wide"


async def _standard_rule_counts(
    session,
    version_ids: list[str],
) -> dict[str, dict[str, int]]:
    if not version_ids:
        return {}
    rows = list(
        (
            await session.scalars(
                select(FirmPolicyRuleRow).where(
                    FirmPolicyRuleRow.policy_version_id.in_(version_ids),
                )
            )
        ).all()
    )
    counts = {version_id: {"total": 0, "authority": 0} for version_id in version_ids}
    for row in rows:
        counts[row.policy_version_id]["total"] += 1
        if row.rule_type == "decision_authority":
            counts[row.policy_version_id]["authority"] += 1
    return counts


def _serialize_standard(version, policy_set, workspace, counts):
    count = counts.get(version.id, {"total": 0, "authority": 0})
    return {
        "policy_set_id": policy_set.id,
        "policy_version_id": version.id,
        "workspace_id": workspace.id,
        "workspace_name": workspace.name,
        "name": policy_set.name,
        "description": policy_set.description,
        "version": version.version,
        "status": version.status,
        "scope": version.scope or {},
        "effective_from": version.effective_from,
        "effective_to": version.effective_to,
        "change_summary": version.change_summary,
        "rule_count": count["total"],
        "authority_rule_count": count["authority"],
        "activated_by_user_id": version.activated_by_user_id,
        "activated_at": version.activated_at,
    }


def _compose_standard_publication(*, version, policy_set, rules) -> dict[str, Any]:
    scope = dict(version.scope or {})
    jurisdictions = [
        *[str(value) for value in scope.get("countries", [])],
        *[str(value) for value in scope.get("jurisdictions", [])],
    ]
    application_by_rule_type = {
        "required_evidence": (
            "Cyrenza checks that the required evidence is present and reviewed before relying on the affected work."
        ),
        "threshold": (
            "Cyrenza tests the relevant calculation and brings any departure to the professional's attention."
        ),
        "required_scenario": ("Cyrenza includes this scenario when it is relevant to the work."),
        "prohibited_condition": ("Cyrenza identifies this condition and does not treat it as cleared."),
        "escalation_trigger": ("Cyrenza surfaces the trigger when the evidence or calculation meets it."),
        "required_approval": ("Cyrenza requests the required human review and does not approve it itself."),
        "decision_authority": (
            "Cyrenza prepares the supporting work and preserves the decision for the authorized professional."
        ),
    }
    importance = {
        "blocking": "required",
        "warning": "attention",
        "information": "guidance",
    }
    expectations = [
        {
            "title": rule.title,
            "guidance": rule.description,
            "importance": importance.get(rule.severity, "guidance"),
            "how_cyrenza_applies": application_by_rule_type.get(
                rule.rule_type,
                "Cyrenza applies this expectation when it is relevant to the work.",
            ),
            "exception_permitted": bool(rule.exception_permitted),
            "authority_role": rule.required_approval_role,
        }
        for rule in sorted(rules, key=lambda item: item.position)
    ]
    return {
        "title": policy_set.name,
        "introduction": (policy_set.description or "The firm's authorized expectations for this professional work."),
        "applicability": {
            "deal_types": [str(value) for value in scope.get("deal_types", [])],
            "asset_classes": [str(value) for value in scope.get("asset_classes", [])],
            "jurisdictions": list(dict.fromkeys(jurisdictions)),
            "firm_wide": _standard_scope_kind(scope) == "firm_wide",
        },
        "expectations": expectations,
        "application_note": (
            "Cyrenza applies this Standard to relevant work, preserves the evidence "
            "and calculations behind each test, and leaves professional judgment "
            "and decision authority with the firm."
        ),
        "version_note": version.change_summary,
    }


def _serialize_set(row):
    return {
        "policy_set_id": row.id,
        "workspace_id": row.workspace_id,
        "name": row.name,
        "description": row.description,
        "status": row.status,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_version(row):
    return {
        "policy_version_id": row.id,
        "policy_set_id": row.policy_set_id,
        "version": row.version,
        "status": row.status,
        "scope": row.scope or {},
        "effective_from": row.effective_from,
        "effective_to": row.effective_to,
        "change_summary": row.change_summary,
        "activated_by_user_id": row.activated_by_user_id,
        "activated_at": row.activated_at,
        "created_at": row.created_at,
    }


def _serialize_candidate(row):
    return {
        "candidate_id": row.id,
        "workspace_id": row.workspace_id,
        "deal_id": row.deal_id,
        "source_type": row.source_type,
        "source_object_id": row.source_object_id,
        "source_snapshot": row.source_snapshot or {},
        "title": row.title,
        "rationale": row.rationale,
        "proposed_scope": row.proposed_scope or {},
        "proposed_rule": row.proposed_rule or {},
        "status": row.status,
        "created_by_user_id": row.created_by_user_id,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "review_note": row.review_note,
        "reviewed_at": row.reviewed_at,
        "promoted_policy_set_id": row.promoted_policy_set_id,
        "promoted_policy_version_id": row.promoted_policy_version_id,
        "promoted_policy_rule_id": row.promoted_policy_rule_id,
        "promoted_by_user_id": row.promoted_by_user_id,
        "promoted_at": row.promoted_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_rule(row):
    return {
        "policy_rule_id": row.id,
        "policy_version_id": row.policy_version_id,
        "rule_code": row.rule_code,
        "category": row.category,
        "rule_type": row.rule_type,
        "severity": row.severity,
        "title": row.title,
        "description": row.description,
        "definition": row.definition or {},
        "failure_message": row.failure_message,
        "exception_permitted": row.exception_permitted,
        "required_approval_role": row.required_approval_role,
        "position": row.position,
    }


def _serialize_evaluation(row):
    return {
        "policy_evaluation_id": row.id,
        "deal_id": row.deal_id,
        "policy_version_id": row.policy_version_id,
        "underwriting_run_id": row.underwriting_run_id,
        "decision_package_id": row.decision_package_id,
        "deliverable_version_id": row.deliverable_version_id,
        "status": row.status,
        "context_snapshot": row.context_snapshot or {},
        "results": row.results or [],
        "evaluated_by": row.evaluated_by,
        "evaluated_at": row.evaluated_at,
    }


def _serialize_exception(row):
    return {
        "policy_exception_id": row.id,
        "policy_evaluation_id": row.policy_evaluation_id,
        "policy_rule_id": row.policy_rule_id,
        "status": row.status,
        "rationale": row.rationale,
        "requested_by_user_id": row.requested_by_user_id,
        "decided_by_user_id": row.decided_by_user_id,
        "decision_note": row.decision_note,
        "decided_at": row.decided_at,
        "created_at": row.created_at,
    }
