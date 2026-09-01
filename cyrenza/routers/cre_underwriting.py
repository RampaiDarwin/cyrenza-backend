"""Deal-native deterministic underwriting run APIs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.analysis import (
    AnalysisPolicyError,
    AnalysisReviewError,
    review_governed_analysis,
    run_governed_analysis,
)
from cyrenza.cre.queries import fetch_analysis_work_ids
from cyrenza.cre.underwriting import UnderwritingReadinessError
from cyrenza.cre.underwriting_inputs import underwriting_input_schema
from cyrenza.models import (
    ArtifactRow,
    DealPolicyEvaluationRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
)
from cyrenza.security.deal_access import require_deal_access

router = APIRouter(tags=["cre-underwriting"])


class UnderwritingRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    professional_work_id: str | None = Field(None, max_length=36)

    purchase_price: Decimal | None = Field(None, gt=0)
    cap_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.25"))
    annual_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.50"))
    property_value: Decimal | None = Field(None, gt=0)
    current_debt_balance: Decimal | None = Field(None, ge=0)
    requested_loan_amount: Decimal | None = Field(None, gt=0)
    loan_term_years: int | None = Field(None, ge=1, le=50)
    debt_placement_objective: Literal[
        "maximize_net_proceeds",
        "minimize_all_in_cost",
        "fastest_execution",
    ] = "maximize_net_proceeds"
    origination_fee_rate: Decimal = Field(Decimal("0.01"), ge=0, le=Decimal("0.10"))
    land_cost: Decimal | None = Field(None, ge=0)
    hard_costs: Decimal | None = Field(None, ge=0)
    soft_costs: Decimal | None = Field(None, ge=0)
    financing_costs: Decimal | None = Field(None, ge=0)
    contingency_rate: Decimal = Field(Decimal("0.05"), ge=0, le=Decimal("0.50"))
    developer_fee: Decimal = Field(Decimal("0"), ge=0)
    development_paid_to_date: Decimal = Field(Decimal("0"), ge=0)
    stabilized_noi: Decimal | None = Field(None, gt=0)
    stabilized_cap_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.25"))
    construction_ltc: Decimal = Field(Decimal("0.65"), gt=0, le=Decimal("0.95"))
    construction_months: int = Field(24, ge=1, le=120)
    construction_annual_rate: Decimal = Field(
        Decimal("0.10"),
        ge=0,
        le=Decimal("0.50"),
    )
    lease_up_months: int = Field(12, ge=0, le=120)
    initial_occupancy_rate: Decimal = Field(Decimal("0"), ge=0, le=1)
    stabilized_occupancy_rate: Decimal = Field(Decimal("0.95"), gt=0, le=1)
    total_area: Decimal | None = Field(None, gt=0)
    sale_price: Decimal | None = Field(None, gt=0)
    sale_cost_rate: Decimal = Field(Decimal("0.02"), ge=0, le=Decimal("0.25"))
    disposition_capex: Decimal = Field(Decimal("0"), ge=0)
    taxes_on_sale: Decimal = Field(Decimal("0"), ge=0)
    adjusted_cost_basis: Decimal | None = Field(None, ge=0)
    disposition_objective: Literal[
        "highest_time_adjusted_net",
        "highest_stated_net",
        "fastest_close",
    ] = "highest_time_adjusted_net"
    sale_process_discount_rate: Decimal = Field(
        Decimal("0.10"),
        ge=0,
        le=Decimal("0.50"),
    )
    monthly_carry_cost: Decimal = Field(Decimal("0"), ge=0)
    initial_equity_invested: Decimal | None = Field(None, gt=0)
    prior_distributions: Decimal = Field(Decimal("0"), ge=0)
    holding_period_years: Decimal | None = Field(None, gt=0, le=Decimal("100"))
    rentable_area: Decimal | None = Field(None, gt=0)
    term_months: int | None = Field(None, ge=1, le=600)
    base_rent_monthly: Decimal | None = Field(None, ge=0)
    annual_escalation_rate: Decimal = Field(
        Decimal("0.03"),
        ge=-Decimal("0.25"),
        le=Decimal("0.50"),
    )
    free_rent_months: int = Field(0, ge=0, le=120)
    recovery_income_monthly: Decimal = Field(Decimal("0"), ge=0)
    landlord_operating_cost_monthly: Decimal = Field(Decimal("0"), ge=0)
    tenant_improvement_allowance: Decimal = Field(Decimal("0"), ge=0)
    leasing_commission: Decimal = Field(Decimal("0"), ge=0)
    other_landlord_costs: Decimal = Field(Decimal("0"), ge=0)
    discount_rate: Decimal = Field(Decimal("0.10"), ge=0, le=Decimal("0.50"))
    existing_base_rent_monthly: Decimal | None = Field(None, ge=0)
    lease_perspective: Literal["landlord", "tenant"] = "landlord"
    tenant_discount_rate: Decimal = Field(
        Decimal("0.10"),
        ge=0,
        le=Decimal("0.50"),
    )
    tenant_operating_cost_monthly: Decimal = Field(Decimal("0"), ge=0)
    tenant_upfront_costs: Decimal = Field(Decimal("0"), ge=0)
    tenant_improvement_cost: Decimal = Field(Decimal("0"), ge=0)
    outstanding_principal: Decimal | None = Field(None, gt=0)
    accrued_interest: Decimal = Field(Decimal("0"), ge=0)
    collateral_value: Decimal | None = Field(None, gt=0)
    current_noi: Decimal | None = Field(None, ge=0)
    current_annual_debt_service: Decimal | None = Field(None, gt=0)
    modified_annual_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.50"))
    modified_amort_years: int = Field(25, ge=1, le=50)
    extension_months: int = Field(24, ge=1, le=120)
    borrower_cash_contribution: Decimal = Field(Decimal("0"), ge=0)
    enforcement_cost_rate: Decimal = Field(Decimal("0.08"), ge=0, le=Decimal("0.50"))
    time_to_recovery_months: int = Field(18, ge=0, le=120)
    recovery_discount_rate: Decimal = Field(Decimal("0.12"), ge=0, le=Decimal("0.50"))
    guarantor_recovery: Decimal = Field(Decimal("0"), ge=0)
    asset_noi_growth_rate: Decimal = Field(
        Decimal("0.03"),
        ge=-Decimal("0.25"),
        le=Decimal("0.25"),
    )
    asset_capex_annual: Decimal = Field(Decimal("0"), ge=0)
    asset_exit_cap_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.25"))
    asset_sale_cost_rate: Decimal = Field(
        Decimal("0.02"),
        ge=0,
        le=Decimal("0.25"),
    )
    asset_discount_rate: Decimal = Field(
        Decimal("0.10"),
        ge=0,
        le=Decimal("0.50"),
    )
    vacancy_rate: Decimal | None = Field(None, ge=0, lt=1)
    gpr_annual: Decimal | None = Field(None, ge=0)
    other_income: Decimal | None = Field(None, ge=0)
    opex_taxes: Decimal | None = Field(None, ge=0)
    opex_insurance: Decimal | None = Field(None, ge=0)
    opex_utilities: Decimal | None = Field(None, ge=0)
    opex_maintenance: Decimal | None = Field(None, ge=0)
    opex_other: Decimal | None = Field(None, ge=0)
    mgmt_fee_rate: Decimal | None = Field(None, ge=0, lt=1)
    reserves: Decimal | None = Field(None, ge=0)
    max_ltv: Decimal | None = Field(None, gt=0, le=Decimal("0.95"))
    min_dscr: Decimal | None = Field(None, ge=1)
    min_debt_yield: Decimal | None = Field(None, gt=0, le=Decimal("0.50"))
    amort_years: int | None = Field(None, ge=1, le=50)
    interest_only: bool = False
    closing_costs: Decimal = Field(Decimal("0"), ge=0)
    upfront_capex: Decimal = Field(Decimal("0"), ge=0)
    financing_fees: Decimal = Field(Decimal("0"), ge=0)
    include_signed_not_commenced: bool = False
    hold_years: int = Field(5, ge=1, le=15)
    rent_growth_rate: Decimal = Field(Decimal("0.03"), ge=-Decimal("0.25"), le=Decimal("0.25"))
    market_rent_growth_rate: Decimal = Field(Decimal("0.03"), ge=-Decimal("0.25"), le=Decimal("0.25"))
    other_income_growth_rate: Decimal = Field(Decimal("0.03"), ge=-Decimal("0.25"), le=Decimal("0.25"))
    expense_growth_rate: Decimal = Field(Decimal("0.04"), ge=-Decimal("0.25"), le=Decimal("0.25"))
    renewal_probability: Decimal = Field(Decimal("0.65"), ge=0, le=1)
    downtime_months: int = Field(6, ge=0, le=36)
    tenant_improvements_per_area: Decimal = Field(Decimal("0"), ge=0)
    leasing_commission_rate: Decimal = Field(Decimal("0.05"), ge=0, le=1)
    recurring_capex_annual: Decimal = Field(Decimal("0"), ge=0)
    exit_cap_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.25"))
    refinance_year: int | None = Field(None, ge=1, le=14)
    refinance_ltv: Decimal = Field(Decimal("0.60"), gt=0, le=Decimal("0.95"))
    refinance_cap_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.25"))
    refinance_rate: Decimal | None = Field(None, gt=0, le=Decimal("0.50"))
    refinance_amort_years: int | None = Field(None, ge=1, le=50)
    refinance_interest_only: bool = False
    refinance_cost_rate: Decimal = Field(Decimal("0.01"), ge=0, le=Decimal("0.25"))
    variance_override_reason: str | None = Field(None, min_length=10, max_length=4000)
    diligence_override_reason: str | None = Field(None, min_length=10, max_length=4000)
    assumption_override_reason: str | None = Field(None, min_length=10, max_length=4000)
    downside_rent_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_other_income_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_vacancy_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_opex_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_cap_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_rate_delta: Decimal | None = Field(None, ge=0, le=Decimal("0.25"))
    upside_rent_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_other_income_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_vacancy_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_opex_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_cap_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_rate_delta: Decimal | None = Field(None, ge=0, le=Decimal("0.25"))
    downside_growth_delta: Decimal = Field(Decimal("0.01"), ge=0, le=Decimal("0.25"))
    downside_renewal_delta: Decimal = Field(Decimal("0.15"), ge=0, le=1)
    downside_downtime_months: int = Field(3, ge=0, le=24)
    downside_exit_cap_delta: Decimal = Field(Decimal("0.005"), ge=0, le=Decimal("0.10"))
    upside_growth_delta: Decimal = Field(Decimal("0.005"), ge=0, le=Decimal("0.25"))
    upside_renewal_delta: Decimal = Field(Decimal("0.10"), ge=0, le=1)
    upside_downtime_months: int = Field(2, ge=0, le=24)
    upside_exit_cap_delta: Decimal = Field(Decimal("0.0025"), ge=0, le=Decimal("0.10"))

    @model_validator(mode="after")
    def require_reason_for_source_overrides(self):
        source_fields = (
            "gpr_annual",
            "other_income",
            "vacancy_rate",
            "opex_taxes",
            "opex_insurance",
            "opex_utilities",
            "opex_maintenance",
            "opex_other",
            "mgmt_fee_rate",
            "reserves",
        )
        if any(getattr(self, field) is not None for field in source_fields):
            if not (self.assumption_override_reason or "").strip():
                raise ValueError(
                    "assumption_override_reason is required when overriding "
                    "rent-roll or operating-statement assumptions"
                )
        return self

    @model_validator(mode="after")
    def validate_refinance_timing(self):
        if self.refinance_year is not None and self.refinance_year >= self.hold_years:
            raise ValueError("refinance_year must be earlier than hold_years")
        return self

    @model_validator(mode="after")
    def validate_lease_terms(self):
        if self.term_months is not None and self.free_rent_months > self.term_months:
            raise ValueError("free_rent_months cannot exceed term_months")
        return self


class UnderwritingReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: Literal["approved", "rejected"]
    note: str | None = Field(None, max_length=4000)

    @model_validator(mode="after")
    def require_rejection_note(self):
        if self.review_status == "rejected" and len((self.note or "").strip()) < 10:
            raise ValueError("A rejection note of at least 10 characters is required")
        return self


class AnalysisInputFieldResponse(BaseModel):
    name: str
    label: str
    kind: str
    required: bool
    default: Any | None = None
    help_text: str | None = None


class AnalysisInputSchemaResponse(BaseModel):
    deal_id: str
    engine: str
    title: str
    description: str
    fields: list[AnalysisInputFieldResponse]
    professional_depth: dict[str, Any]


class AnalysisRunResponse(BaseModel):
    run_id: str
    deal_id: str
    professional_work_id: str | None = None
    status: str
    review_status: str
    review_note: str | None = None
    reviewed_by_user_id: str | None = None
    reviewed_at: datetime | None = None
    source_snapshot: dict[str, Any]
    assumptions: dict[str, Any]
    readiness: dict[str, Any]
    metrics: dict[str, Any]
    warnings: list[Any]
    variance_override_reason: str | None = None
    model_artifact_id: str | None = None
    production_deliverable_id: str | None = None
    production_version_id: str | None = None
    policy_evaluation_ids: list[str] = Field(default_factory=list)
    error: str | None = None
    created_by_user_id: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class AnalysisScenarioResponse(BaseModel):
    scenario_id: str
    scenario_name: Literal["base", "downside", "upside"]
    assumptions: dict[str, Any]
    metrics: dict[str, Any]


class AnalysisArtifactResponse(BaseModel):
    artifact_id: str
    deal_id: str | None = None
    title: str
    format: str
    size_bytes: int
    download_url: str | None = None
    metadata: dict[str, Any]


class AnalysisPolicyEvaluationResponse(BaseModel):
    policy_evaluation_id: str
    policy_version_id: str
    status: str
    results: list[dict[str, Any]]
    evaluated_at: datetime


class AnalysisRunDetailResponse(BaseModel):
    run: AnalysisRunResponse
    scenarios: list[AnalysisScenarioResponse]
    artifact: AnalysisArtifactResponse | None = None
    policy_evaluations: list[AnalysisPolicyEvaluationResponse] = Field(default_factory=list)
    currency: str | None = None


class AnalysisRunListResponse(BaseModel):
    count: int
    runs: list[AnalysisRunResponse]


class AnalysisRunEnvelope(BaseModel):
    run: AnalysisRunResponse


@router.get(
    "/professional-work/{work_id}/analysis/runs/{run_id}",
    response_model=AnalysisRunDetailResponse,
    include_in_schema=False,
)
async def get_professional_work_analysis_run(
    work_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Open deterministic analysis through its canonical Work owner."""

    work = await session.get(ProfessionalWorkRow, work_id)
    if work is None or work.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Professional Work not found")
    await require_workspace_member(
        work.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    run = await session.scalar(
        select(DealUnderwritingRunRow).where(
            DealUnderwritingRunRow.id == run_id,
            DealUnderwritingRunRow.tenant_id == auth.tenant_id,
            DealUnderwritingRunRow.workspace_id == work.workspace_id,
        )
    )
    component_owner = None
    if run is not None and run.professional_work_id != work.id:
        component_owner = await session.scalar(
            select(ProfessionalWorkComponentRow.id).where(
                ProfessionalWorkComponentRow.professional_work_id == work.id,
                ProfessionalWorkComponentRow.analysis_run_id == run.id,
            )
        )
    if run is None or (run.professional_work_id != work.id and component_owner is None):
        raise HTTPException(404, "Analysis run not found")
    scenarios = list(
        (
            await session.scalars(
                select(DealUnderwritingScenarioRow)
                .where(DealUnderwritingScenarioRow.underwriting_run_id == run.id)
                .order_by(DealUnderwritingScenarioRow.scenario_name)
            )
        ).all()
    )
    artifact = await session.get(ArtifactRow, run.model_artifact_id) if run.model_artifact_id else None
    policy_evaluations = await _policy_evaluations(session, run.id)
    return {
        "run": _serialize_run(run, professional_work_id=work.id),
        "scenarios": [_serialize_scenario(row) for row in scenarios],
        "artifact": _serialize_artifact(artifact) if artifact else None,
        "policy_evaluations": [_serialize_policy_evaluation(row) for row in policy_evaluations],
        "currency": await session.scalar(select(DealRow.currency).where(DealRow.id == run.deal_id)),
    }


@router.get(
    "/deals/{deal_id}/analysis/input-schema",
    response_model=AnalysisInputSchemaResponse,
)
@router.get(
    "/deals/{deal_id}/underwriting/input-schema",
    include_in_schema=False,
)
async def get_underwriting_input_schema(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    return {"deal_id": deal.id, **underwriting_input_schema(deal.deal_type)}


@router.post(
    "/deals/{deal_id}/analysis/runs",
    status_code=201,
    response_model=AnalysisRunDetailResponse,
)
@router.post(
    "/deals/{deal_id}/underwriting/runs",
    status_code=201,
    include_in_schema=False,
)
async def create_underwriting_run(
    deal_id: str,
    body: UnderwritingRunRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    try:
        requested = body.model_dump(exclude_none=True, exclude_unset=True)
        professional_work_id = requested.pop("professional_work_id", None)
        governed = await run_governed_analysis(
            session,
            deal=deal,
            user_id=auth.user_id,
            requested=requested,
            professional_work_id=professional_work_id,
        )
    except UnderwritingReadinessError as exc:
        raise HTTPException(
            409,
            {
                "code": "underwriting_not_ready",
                "run_id": exc.run_id,
                "readiness": exc.readiness,
            },
        ) from exc
    result = governed.execution
    policy_evaluations = governed.policy_evaluations
    return {
        "run": _serialize_run(
            result.run,
            professional_work_id=governed.professional_work_id,
        ),
        "scenarios": [_serialize_scenario(row) for row in result.scenarios],
        "artifact": _serialize_artifact(result.artifact),
        "policy_evaluations": [_serialize_policy_evaluation(row) for row in policy_evaluations],
        "currency": deal.currency,
    }


@router.get(
    "/deals/{deal_id}/analysis/runs",
    response_model=AnalysisRunListResponse,
)
@router.get(
    "/deals/{deal_id}/underwriting/runs",
    include_in_schema=False,
)
async def list_underwriting_runs(
    deal_id: str,
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(DealUnderwritingRunRow)
                .where(
                    DealUnderwritingRunRow.tenant_id == auth.tenant_id,
                    DealUnderwritingRunRow.deal_id == deal.id,
                )
                .order_by(DealUnderwritingRunRow.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    work_ids = await _professional_work_ids(session, [row.id for row in rows])
    return {
        "count": len(rows),
        "runs": [_serialize_run(row, professional_work_id=work_ids.get(row.id)) for row in rows],
    }


@router.get(
    "/deals/{deal_id}/analysis/runs/{run_id}",
    response_model=AnalysisRunDetailResponse,
)
@router.get(
    "/deals/{deal_id}/underwriting/runs/{run_id}",
    include_in_schema=False,
)
async def get_underwriting_run(
    deal_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    run = await session.get(DealUnderwritingRunRow, run_id)
    if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
        raise HTTPException(404, "Underwriting run not found")
    scenarios = list(
        (
            await session.scalars(
                select(DealUnderwritingScenarioRow)
                .where(DealUnderwritingScenarioRow.underwriting_run_id == run.id)
                .order_by(DealUnderwritingScenarioRow.scenario_name)
            )
        ).all()
    )
    artifact = await session.get(ArtifactRow, run.model_artifact_id) if run.model_artifact_id else None
    policy_evaluations = await _policy_evaluations(session, run.id)
    professional_work_id = await _professional_work_id(session, run.id)
    return {
        "run": _serialize_run(run, professional_work_id=professional_work_id),
        "scenarios": [_serialize_scenario(row) for row in scenarios],
        "artifact": _serialize_artifact(artifact) if artifact else None,
        "policy_evaluations": [_serialize_policy_evaluation(row) for row in policy_evaluations],
        "currency": deal.currency,
    }


@router.post(
    "/deals/{deal_id}/analysis/runs/{run_id}/review",
    response_model=AnalysisRunEnvelope,
)
@router.post(
    "/deals/{deal_id}/underwriting/runs/{run_id}/review",
    include_in_schema=False,
)
async def review_underwriting_run(
    deal_id: str,
    run_id: str,
    body: UnderwritingReviewRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    run = await session.get(DealUnderwritingRunRow, run_id)
    if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
        raise HTTPException(404, "Underwriting run not found")
    try:
        run = await review_governed_analysis(
            session,
            deal=deal,
            run=run,
            user_id=auth.user_id,
            review_status=body.review_status,
            note=body.note,
        )
    except AnalysisPolicyError as exc:
        raise HTTPException(
            409,
            {
                "code": "firm_policy_not_satisfied",
                "policy_evaluations": [_serialize_policy_evaluation(row) for row in exc.evaluations],
            },
        ) from exc
    except AnalysisReviewError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {
        "run": _serialize_run(
            run,
            professional_work_id=await _professional_work_id(session, run.id),
        )
    }


async def _load_deal(deal_id, auth, session, *, min_role="viewer"):
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role=min_role,
    )


def _serialize_run(row, *, professional_work_id=None):
    return {
        "run_id": row.id,
        "deal_id": row.deal_id,
        "professional_work_id": professional_work_id,
        "status": row.status,
        "review_status": row.review_status,
        "review_note": row.review_note,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "source_snapshot": row.source_snapshot or {},
        "assumptions": row.assumptions or {},
        "readiness": row.readiness or {},
        "metrics": row.metrics or {},
        "warnings": row.warnings or [],
        "variance_override_reason": row.variance_override_reason,
        "model_artifact_id": row.model_artifact_id,
        "production_deliverable_id": row.production_deliverable_id,
        "production_version_id": row.production_version_id,
        "policy_evaluation_ids": row.policy_evaluation_ids or [],
        "error": row.error,
        "created_by_user_id": row.created_by_user_id,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
    }


async def _professional_work_id(session, run_id: str) -> str | None:
    return await session.scalar(
        select(ProfessionalWorkComponentRow.professional_work_id)
        .where(ProfessionalWorkComponentRow.analysis_run_id == run_id)
        .limit(1)
    )


async def _professional_work_ids(session, run_ids: list[str]) -> dict[str, str]:
    return await fetch_analysis_work_ids(session, run_ids)


def _serialize_scenario(row):
    return {
        "scenario_id": row.id,
        "scenario_name": row.scenario_name,
        "assumptions": row.assumptions or {},
        "metrics": row.metrics or {},
    }


def _serialize_artifact(row):
    return {
        "artifact_id": row.id,
        "deal_id": row.deal_id,
        "title": row.title,
        "format": row.format,
        "size_bytes": row.size_bytes,
        "download_url": row.download_url,
        "metadata": row.metadata_ or {},
    }


async def _policy_evaluations(session, run_id):
    return list(
        (
            await session.scalars(
                select(DealPolicyEvaluationRow)
                .where(DealPolicyEvaluationRow.underwriting_run_id == run_id)
                .order_by(DealPolicyEvaluationRow.evaluated_at)
            )
        ).all()
    )


def _serialize_policy_evaluation(row):
    return {
        "policy_evaluation_id": row.id,
        "policy_version_id": row.policy_version_id,
        "status": row.status,
        "results": row.results or [],
        "evaluated_at": row.evaluated_at,
    }
