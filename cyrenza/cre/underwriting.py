"""Deal-native acquisition underwriting orchestration."""
from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from cyrenza.cre.financial_engine import (
    annual_debt_service,
    cap_rate,
    cash_on_cash,
    debt_yield,
    dscr,
    effective_gross_income,
    equity_required,
    expense_ratio,
    expense_ratio_flag,
    net_operating_income,
    size_loan,
    value_from_cap,
)
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    DealVarianceRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
)


class UnderwritingReadinessError(ValueError):
    def __init__(self, run_id: str, readiness: dict):
        super().__init__("Deal is not ready for underwriting")
        self.run_id = run_id
        self.readiness = readiness


@dataclass(frozen=True)
class UnderwritingExecutionResult:
    run: DealUnderwritingRunRow
    scenarios: list[DealUnderwritingScenarioRow]
    artifact: ArtifactRow


async def execute_acquisition_underwriting(
    session,
    *,
    deal: DealRow,
    user_id: str,
    requested: dict,
) -> UnderwritingExecutionResult:
    source_snapshot, documents = await _source_snapshot(session, deal)
    readiness = await _readiness(session, deal, documents, requested)
    run = DealUnderwritingRunRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        status="running" if readiness["ready"] else "blocked",
        source_snapshot=source_snapshot,
        readiness=readiness,
        variance_override_reason=requested.get("variance_override_reason"),
        created_by_user_id=user_id,
    )
    session.add(run)
    await session.flush()
    if not readiness["ready"]:
        run.completed_at = datetime.now(UTC)
        await session.commit()
        raise UnderwritingReadinessError(run.id, readiness)

    warnings: list[str] = list(readiness["warnings"])
    inputs, assumption_sources, portfolio_metrics = await _derive_inputs(
        session,
        deal=deal,
        documents=documents,
        requested=requested,
        warnings=warnings,
    )
    overridden_fields = sorted(
        key for key, detail in assumption_sources.items()
        if detail.get("source_deal_document_id")
    )
    readiness = {
        **readiness,
        "assumption_sources": assumption_sources,
        "assumption_overrides": {
            "fields": overridden_fields,
            "reason": requested.get("assumption_override_reason"),
        },
        "overrides": {
            "variance": requested.get("variance_override_reason"),
            "diligence": requested.get("diligence_override_reason"),
        },
    }
    run.readiness = readiness
    scenarios = _scenario_rows(
        run, deal, inputs, requested, portfolio_metrics=portfolio_metrics,
    )
    run.assumptions = _json_numbers(inputs)
    run.metrics = scenarios[0].metrics
    run.warnings = warnings
    session.add_all(scenarios)
    await session.flush()

    try:
        artifact = await _persist_workbook(
            session, deal=deal, run=run, inputs=inputs, scenarios=scenarios,
        )
    # rationale: the durable run must record model-storage failures before the API returns an error
    except Exception as exc:
        run.status = "failed"
        run.error = str(exc)[:1000]
        run.completed_at = datetime.now(UTC)
        await session.commit()
        raise
    run.model_artifact_id = artifact.id
    run.status = "completed"
    run.completed_at = datetime.now(UTC)
    deal.stage = "underwriting"
    await session.commit()
    await session.refresh(run)
    return UnderwritingExecutionResult(run=run, scenarios=scenarios, artifact=artifact)


async def _source_snapshot(session, deal):
    documents = {}
    snapshot = {}
    for kind in ("rent_roll", "operating_statement"):
        document = await session.scalar(
            select(DealDocumentRow)
            .where(
                DealDocumentRow.tenant_id == deal.tenant_id,
                DealDocumentRow.deal_id == deal.id,
                DealDocumentRow.document_kind == kind,
                DealDocumentRow.extraction_status == "extracted",
            )
            .order_by(
                DealDocumentRow.is_primary.desc(),
                DealDocumentRow.created_at.desc(),
            )
            .limit(1)
        )
        documents[kind] = document
        if document is not None:
            snapshot[kind] = {
                "deal_document_id": document.id,
                "vault_file_id": document.vault_file_id,
                "as_of_date": str(document.as_of_date) if document.as_of_date else None,
                "effective_date": (
                    str(document.effective_date) if document.effective_date else None
                ),
            }
    lease_documents = list((await session.scalars(
        select(DealDocumentRow).where(
            DealDocumentRow.tenant_id == deal.tenant_id,
            DealDocumentRow.deal_id == deal.id,
            DealDocumentRow.document_kind.in_({"lease", "lease_amendment"}),
            DealDocumentRow.extraction_status == "extracted",
        )
    )).all())
    documents["leases"] = lease_documents
    snapshot["leases"] = [
        {"deal_document_id": row.id, "vault_file_id": row.vault_file_id}
        for row in lease_documents
    ]
    return snapshot, documents


async def _readiness(session, deal, documents, requested):
    material_variances = int(await session.scalar(
        select(func.count()).select_from(DealVarianceRow).where(
            DealVarianceRow.tenant_id == deal.tenant_id,
            DealVarianceRow.deal_id == deal.id,
            DealVarianceRow.status == "open",
            DealVarianceRow.materiality == "material",
        )
    ) or 0)
    override = (requested.get("variance_override_reason") or "").strip()
    blocking_issues = int(await session.scalar(
        select(func.count()).select_from(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.tenant_id == deal.tenant_id,
            DealDiligenceIssueRow.deal_id == deal.id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
            DealDiligenceIssueRow.severity.in_({"critical", "high"}),
        )
    ) or 0)
    diligence_override = (
        requested.get("diligence_override_reason") or ""
    ).strip()
    price = requested.get("purchase_price") or deal.target_price
    checks = [
        _check("rent_roll", documents["rent_roll"] is not None, True,
               "An extracted rent roll is required."),
        _check("operating_statement", documents["operating_statement"] is not None, True,
               "An extracted operating statement is required."),
        _check("purchase_price", price is not None and Decimal(str(price)) > 0, True,
               "Set deal.target_price or provide purchase_price."),
        _check("cap_rate", requested.get("cap_rate") is not None, True,
               "A going-in capitalization rate is required."),
        _check("annual_rate", requested.get("annual_rate") is not None, True,
               "A debt interest rate is required."),
        _check(
            "material_variances",
            material_variances == 0 or bool(override),
            True,
            (
                f"{material_variances} material variance(s) remain open; resolve them "
                "or provide variance_override_reason."
            ),
        ),
        _check(
            "diligence_issues",
            blocking_issues == 0 or bool(diligence_override),
            True,
            (
                f"{blocking_issues} critical or high diligence issue(s) remain "
                "open; resolve them or provide diligence_override_reason."
            ),
        ),
    ]
    warnings = []
    table_specs = (
        ("rent_roll", RentRollEntryRow, [documents["rent_roll"]]),
        (
            "operating_statement",
            OperatingStatementLineRow,
            [documents["operating_statement"]],
        ),
        ("lease", LeaseRecordRow, documents["leases"]),
    )
    for name, model, source_documents in table_specs:
        source_documents = [row for row in source_documents if row is not None]
        if not source_documents:
            continue
        document_ids = [row.id for row in source_documents]
        total_rows = int(await session.scalar(
            select(func.count()).select_from(model).where(
                model.tenant_id == deal.tenant_id,
                model.deal_id == deal.id,
                model.deal_document_id.in_(document_ids),
            )
        ) or 0)
        review_pending = int(await session.scalar(
            select(func.count()).select_from(model).where(
                model.tenant_id == deal.tenant_id,
                model.deal_id == deal.id,
                model.deal_document_id.in_(document_ids),
                model.review_status.notin_({"approved", "corrected"}),
            )
        ) or 0)
        checks.append(_check(
            f"{name}_rows",
            total_rows > 0,
            True,
            f"The extracted {name.replace('_', ' ')} contains no normalized rows.",
        ))
        checks.append(_check(
            f"{name}_review",
            review_pending == 0,
            True,
            f"{review_pending} {name.replace('_', ' ')} row(s) remain unreviewed.",
        ))
    if not documents["leases"]:
        warnings.append("No extracted lease abstracts are included in this run snapshot.")
    if material_variances and override:
        warnings.append(
            f"Analyst override accepted for {material_variances} open material variance(s)."
        )
    if blocking_issues and diligence_override:
        warnings.append(
            f"Analyst override accepted for {blocking_issues} open critical "
            "or high diligence issue(s)."
        )
    return {
        "ready": all(item["passed"] for item in checks if item["blocking"]),
        "checks": checks,
        "open_material_variance_count": material_variances,
        "open_blocking_diligence_issue_count": blocking_issues,
        "warnings": warnings,
    }


def _check(name, passed, blocking, detail):
    return {
        "name": name,
        "passed": bool(passed),
        "blocking": blocking,
        "detail": None if passed else detail,
    }


async def _derive_inputs(session, *, deal, documents, requested, warnings):
    rent_rows = list((await session.scalars(
        select(RentRollEntryRow).where(
            RentRollEntryRow.tenant_id == deal.tenant_id,
            RentRollEntryRow.deal_id == deal.id,
            RentRollEntryRow.deal_document_id == documents["rent_roll"].id,
        )
    )).all())
    statement_rows = list((await session.scalars(
        select(OperatingStatementLineRow).where(
            OperatingStatementLineRow.tenant_id == deal.tenant_id,
            OperatingStatementLineRow.deal_id == deal.id,
            OperatingStatementLineRow.deal_document_id
            == documents["operating_statement"].id,
        )
    )).all())
    current = [
        row for row in rent_rows
        if row.occupancy_status in {"occupied", "holdover"}
    ]
    future = [row for row in rent_rows if row.occupancy_status == "signed_not_commenced"]
    current_rent = sum(
        (Decimal(row.base_rent_annual or 0) for row in current), Decimal("0"),
    )
    future_rent = sum(
        (Decimal(row.base_rent_annual or 0) for row in future), Decimal("0"),
    )
    vacant = [row for row in rent_rows if row.occupancy_status == "vacant"]
    vacant_market = sum(
        (Decimal(row.market_rent_monthly or 0) * Decimal("12") for row in vacant),
        Decimal("0"),
    )
    if vacant and not vacant_market:
        warnings.append(
            "Vacant rent-roll rows have no market rent; GPR excludes their potential rent."
        )
    # Future leases are potential rent, but remain physically vacant until the
    # analyst explicitly elects a stabilized treatment.
    gpr = current_rent + future_rent + vacant_market
    total_area = sum((Decimal(row.rentable_area or 0) for row in rent_rows), Decimal("0"))
    vacancy_rows = vacant if requested.get("include_signed_not_commenced") else vacant + future
    vacant_area = sum(
        (Decimal(row.rentable_area or 0) for row in vacancy_rows), Decimal("0"),
    )
    derived_vacancy = float(vacant_area / total_area) if total_area else 0.0
    if future:
        treatment = "stabilized" if requested.get("include_signed_not_commenced") else "vacant"
        warnings.append(
            f"{len(future)} signed-not-commenced lease(s) are treated as {treatment}; "
            f"their annual contracted rent is {float(future_rent):,.2f}."
        )
    by_category = _statement_totals(statement_rows)
    other_opex_categories = {
        "payroll", "security", "cleaning", "landscaping", "administrative",
        "other_operating_expense",
    }
    other_income_categories = {"recoveries", "parking_income", "other_income"}
    vacancy_rate = float(_value(requested, "vacancy_rate", derived_vacancy))
    egi_before_management = float(gpr) + float(sum(
        (by_category.get(key, Decimal("0")) for key in other_income_categories),
        Decimal("0"),
    )) - float(gpr) * vacancy_rate
    actual_management = by_category.get("property_management", Decimal("0"))
    derived_management_rate = (
        float(actual_management) / egi_before_management
        if actual_management and egi_before_management > 0 else 0.035
    )
    inputs = {
        "gpr_annual": float(gpr),
        "other_income": float(sum(
            (by_category.get(key, Decimal("0")) for key in other_income_categories),
            Decimal("0"),
        )),
        "vacancy_rate": vacancy_rate,
        "opex_taxes": float(by_category.get("property_tax", 0)),
        "opex_insurance": float(by_category.get("insurance", 0)),
        "opex_utilities": float(by_category.get("utilities", 0)),
        "opex_maintenance": float(by_category.get("repairs_maintenance", 0)),
        "opex_other": float(sum(
            (by_category.get(key, Decimal("0")) for key in other_opex_categories),
            Decimal("0"),
        )),
        "mgmt_fee_rate": float(_value(requested, "mgmt_fee_rate", derived_management_rate)),
        "reserves": float(by_category.get("reserves", 0)),
        "purchase_price": float(requested.get("purchase_price") or deal.target_price),
        "cap_rate": float(requested["cap_rate"]),
        "max_ltv": float(_value(requested, "max_ltv", 0.65)),
        "min_dscr": float(_value(requested, "min_dscr", 1.25)),
        "min_debt_yield": float(_value(requested, "min_debt_yield", 0.10)),
        "annual_rate": float(requested["annual_rate"]),
        "amort_years": int(_value(requested, "amort_years", 20)),
        "interest_only": bool(requested.get("interest_only", False)),
        "closing_costs": float(requested.get("closing_costs", 0)),
        "upfront_capex": float(requested.get("upfront_capex", 0)),
        "financing_fees": float(requested.get("financing_fees", 0)),
    }
    for key in (
        "gpr_annual", "other_income", "opex_taxes", "opex_insurance",
        "opex_utilities", "opex_maintenance", "opex_other", "reserves",
    ):
        if requested.get(key) is not None:
            inputs[key] = float(requested[key])
    warnings.extend(_default_warnings(requested))
    source_document_ids = {
        "rent_roll": documents["rent_roll"].id,
        "operating_statement": documents["operating_statement"].id,
    }
    source_map = {
        "gpr_annual": "rent_roll", "vacancy_rate": "rent_roll",
        "other_income": "operating_statement", "opex_taxes": "operating_statement",
        "opex_insurance": "operating_statement", "opex_utilities": "operating_statement",
        "opex_maintenance": "operating_statement", "opex_other": "operating_statement",
        "mgmt_fee_rate": "operating_statement", "reserves": "operating_statement",
    }
    assumption_sources = {}
    for key, source in source_map.items():
        if requested.get(key) is not None:
            assumption_sources[key] = {
                "source": "analyst",
                "source_deal_document_id": source_document_ids[source],
            }
        else:
            assumption_sources[key] = {
                "source": source,
                "deal_document_id": source_document_ids[source],
            }
    assumption_sources.update({
        "purchase_price": {"source": "analyst" if requested.get("purchase_price") else "deal"},
        "cap_rate": {"source": "analyst"},
        "annual_rate": {"source": "analyst"},
        "max_ltv": {"source": "analyst" if requested.get("max_ltv") else "default"},
        "min_dscr": {"source": "analyst" if requested.get("min_dscr") else "default"},
        "min_debt_yield": {
            "source": "analyst" if requested.get("min_debt_yield") else "default",
        },
        "amort_years": {"source": "analyst" if requested.get("amort_years") else "default"},
    })
    return inputs, assumption_sources, _portfolio_metrics(
        rent_rows,
        as_of_date=documents["rent_roll"].as_of_date
        or documents["rent_roll"].effective_date,
    )


def _statement_totals(rows):
    totals = {}
    excluded = {
        "net_operating_income", "effective_gross_income", "total_revenue",
        "total_operating_expenses", "capital_expenditure", "debt_service",
        "rental_income", "gross_potential_rent", "vacancy_loss", "concessions",
        "bad_debt",
    }
    for row in rows:
        if row.normalized_category in excluded:
            continue
        amount = Decimal(row.normalized_amount or row.amount or 0)
        totals[row.normalized_category] = totals.get(
            row.normalized_category, Decimal("0"),
        ) + amount
    return totals


def _portfolio_metrics(rows, *, as_of_date=None):
    as_of = as_of_date or datetime.now(UTC).date()
    if isinstance(as_of, datetime):
        as_of = as_of.date()
    current = [
        row for row in rows
        if row.occupancy_status in {"occupied", "holdover"}
    ]
    total_area = sum((float(row.rentable_area or 0) for row in rows), 0.0)
    occupied_area = sum((float(row.rentable_area or 0) for row in current), 0.0)
    current_rent = sum((float(row.base_rent_annual or 0) for row in current), 0.0)
    tenant_rent = {}
    tenant_area = {}
    for row in current:
        tenant = (row.tenant_name or "Unidentified tenant").strip()
        tenant_rent[tenant] = tenant_rent.get(tenant, 0.0) + float(
            row.base_rent_annual or 0
        )
        tenant_area[tenant] = tenant_area.get(tenant, 0.0) + float(
            row.rentable_area or 0
        )
    top_rent_tenant = max(tenant_rent, key=tenant_rent.get) if tenant_rent else None
    top_area_tenant = max(tenant_area, key=tenant_area.get) if tenant_area else None
    dated = [
        row for row in current
        if row.lease_expiration_date and row.lease_expiration_date > as_of
    ]
    dated_rent = sum((float(row.base_rent_annual or 0) for row in dated), 0.0)
    weighted_days = sum(
        float(row.base_rent_annual or 0) * (row.lease_expiration_date - as_of).days
        for row in dated
    )
    market_rows = [row for row in rows if row.market_rent_monthly is not None]
    metrics = {
        "rent_roll_row_count": len(rows),
        "current_lease_count": len(current),
        "signed_not_commenced_count": sum(
            row.occupancy_status == "signed_not_commenced" for row in rows
        ),
        "total_rentable_area": total_area,
        "occupied_rentable_area": occupied_area,
        "physical_occupancy": occupied_area / total_area if total_area else None,
        "annual_in_place_rent": current_rent,
        "market_rent_coverage": len(market_rows) / len(rows) if rows else None,
        "top_tenant_by_rent": top_rent_tenant,
        "top_tenant_rent_concentration": (
            tenant_rent[top_rent_tenant] / current_rent
            if top_rent_tenant and current_rent else None
        ),
        "top_tenant_by_area": top_area_tenant,
        "top_tenant_area_concentration": (
            tenant_area[top_area_tenant] / occupied_area
            if top_area_tenant and occupied_area else None
        ),
        "walt_years_by_rent": (
            weighted_days / dated_rent / 365.25
            if dated_rent else None
        ),
    }
    for months, days in ((12, 365), (24, 730), (36, 1096)):
        expiring_rent = sum(
            float(row.base_rent_annual or 0)
            for row in current
            if row.lease_expiration_date
            and as_of < row.lease_expiration_date <= as_of + timedelta(days=days)
        )
        metrics[f"lease_expiry_rent_{months}m"] = expiring_rent
        metrics[f"lease_expiry_exposure_{months}m"] = (
            expiring_rent / current_rent if current_rent else None
        )
    return metrics


def _scenario_rows(run, deal, base_inputs, requested, *, portfolio_metrics=None):
    downside = dict(base_inputs)
    downside["gpr_annual"] *= 1 - float(_value(requested, "downside_rent_delta", 0.05))
    downside["other_income"] *= 1 - float(
        _value(requested, "downside_other_income_delta", 0.05)
    )
    downside["vacancy_rate"] = min(
        0.99,
        downside["vacancy_rate"]
        + float(_value(requested, "downside_vacancy_delta", 0.03)),
    )
    _scale_opex(
        downside, 1 + float(_value(requested, "downside_opex_delta", 0.075)),
    )
    downside["cap_rate"] += float(_value(requested, "downside_cap_delta", 0.005))
    downside["annual_rate"] += float(_value(requested, "downside_rate_delta", 0.01))

    upside = dict(base_inputs)
    upside["gpr_annual"] *= 1 + float(_value(requested, "upside_rent_delta", 0.05))
    upside["other_income"] *= 1 + float(
        _value(requested, "upside_other_income_delta", 0.03)
    )
    upside["vacancy_rate"] = max(
        0.0,
        upside["vacancy_rate"]
        - float(_value(requested, "upside_vacancy_delta", 0.01)),
    )
    _scale_opex(
        upside, 1 - float(_value(requested, "upside_opex_delta", 0.025)),
    )
    upside["cap_rate"] = max(
        0.0001,
        upside["cap_rate"] - float(_value(requested, "upside_cap_delta", 0.0025)),
    )
    upside["annual_rate"] = max(
        0.0001,
        upside["annual_rate"] - float(_value(requested, "upside_rate_delta", 0.0)),
    )
    return [
        DealUnderwritingScenarioRow(
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            underwriting_run_id=run.id,
            scenario_name=name,
            assumptions=_json_numbers(inputs),
            metrics=_json_numbers({
                **(portfolio_metrics or {}),
                **_calculate_metrics(inputs),
            }),
        )
        for name, inputs in (("base", base_inputs), ("downside", downside), ("upside", upside))
    ]


def _calculate_metrics(inputs):
    egi = effective_gross_income(
        inputs["gpr_annual"], inputs["other_income"],
        inputs["gpr_annual"] * inputs["vacancy_rate"],
    )
    management = egi * inputs["mgmt_fee_rate"]
    opex = sum(inputs[key] for key in (
        "opex_taxes", "opex_insurance", "opex_utilities",
        "opex_maintenance", "opex_other", "reserves",
    )) + management
    noi = net_operating_income(egi, opex)
    ratio = expense_ratio(opex, egi) if egi else None
    acquisition_costs = sum(inputs[key] for key in (
        "closing_costs", "upfront_capex", "financing_fees",
    ))
    total_cost_basis = inputs["purchase_price"] + acquisition_costs
    base_metrics = {
        "effective_gross_income": egi,
        "management_fee": management,
        "operating_expenses": opex,
        "net_operating_income": noi,
        "expense_ratio": ratio,
        "expense_ratio_warning": expense_ratio_flag(ratio) if ratio is not None else None,
        "going_in_cap_rate": cap_rate(noi, inputs["purchase_price"]),
        "implied_value": value_from_cap(noi, inputs["cap_rate"]),
        "acquisition_costs": acquisition_costs,
        "total_cost_basis": total_cost_basis,
        "interest_only": inputs["interest_only"],
    }
    if noi <= 0:
        return {
            **base_metrics,
            "financeable": False,
            "binding_constraint": "unfinanceable",
            "max_loan": 0.0,
            "equity_required": total_cost_basis,
            "levered_cash_flow": noi,
        }
    sizing = size_loan(
        value=inputs["purchase_price"], noi=noi,
        max_ltv=inputs["max_ltv"], min_dscr=inputs["min_dscr"],
        min_debt_yield=inputs["min_debt_yield"],
        annual_rate=inputs["annual_rate"], amort_years=inputs["amort_years"],
        interest_only=inputs["interest_only"],
    )
    debt_service = annual_debt_service(
        sizing.max_loan, inputs["annual_rate"], inputs["amort_years"],
        inputs["interest_only"],
    )
    equity = equity_required(inputs["purchase_price"], sizing.max_loan, acquisition_costs)
    levered_cash_flow = noi - debt_service
    return {
        **base_metrics,
        "financeable": True,
        "ltv_loan": sizing.ltv_loan,
        "dscr_loan": sizing.dscr_loan,
        "debt_yield_loan": sizing.debt_yield_loan,
        "max_loan": sizing.max_loan,
        "binding_constraint": sizing.binding_constraint,
        "annual_debt_service": debt_service,
        "debt_constant": debt_service / sizing.max_loan if sizing.max_loan else None,
        "actual_ltv": sizing.max_loan / inputs["purchase_price"],
        "dscr": dscr(noi, debt_service),
        "debt_yield": debt_yield(noi, sizing.max_loan),
        "equity_required": equity,
        "levered_cash_flow": levered_cash_flow,
        "cash_on_cash": (
            cash_on_cash(noi, debt_service, equity) if equity else None
        ),
    }


async def _persist_workbook(session, *, deal, run, inputs, scenarios):
    from cyrenza.tools.artifact_renderers._xlsx_model import build_underwriting_model
    from cyrenza.vault.storage import store_artifact

    title = f"{deal.name} - Acquisition Underwriting"
    artifact_id = str(uuid.uuid4())
    file_bytes = _add_deal_sheets(
        build_underwriting_model(inputs, title=title),
        source_snapshot=run.source_snapshot,
        scenarios=scenarios,
    )
    filename = f"{_slugify(title)}.xlsx"
    storage_path, download_url = await store_artifact(
        artifact_id=artifact_id,
        filename=filename,
        content=file_bytes,
        tenant_id=deal.tenant_id,
    )
    artifact = ArtifactRow(
        id=artifact_id,
        tenant_id=deal.tenant_id,
        conversation_id=None,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        message_id=None,
        title=title,
        format="xlsx",
        storage_path=storage_path,
        size_bytes=len(file_bytes),
        download_url=download_url,
        artifact_type="underwriting_model",
        review_status="not_reviewed",
        metadata_={
            "underwriting_run_id": run.id,
            "live_formulas": True,
            "source_snapshot": run.source_snapshot,
            "assumptions": _json_numbers(inputs),
            "sheets": [
                "Assumptions", "Model", "Sensitivity", "Scenario Summary", "Sources",
            ],
        },
    )
    session.add(artifact)
    await session.flush()
    ordinal = 0
    for kind, source in _snapshot_sources(run.source_snapshot):
        session.add(ArtifactProvenanceRow(
            artifact_id=artifact.id,
            tenant_id=deal.tenant_id,
            marker_id=f"deal-source:{source['deal_document_id']}",
            source_file_id=source["vault_file_id"],
            source_type="vault",
            ordinal=ordinal,
            resolution_status="resolved",
            provenance_detail={
                "document_kind": kind,
                "deal_document_id": source["deal_document_id"],
                "underwriting_run_id": run.id,
            },
        ))
        ordinal += 1
    await session.flush()
    return artifact


def _add_deal_sheets(file_bytes, *, source_snapshot, scenarios):
    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(file_bytes))
    scenario_sheet = workbook.create_sheet("Scenario Summary")
    scenario_sheet.append([
        "Scenario", "GPR", "Other Income", "Vacancy", "Cap Rate", "Debt Rate",
        "NOI", "Implied Value", "Max Loan", "Binding Constraint", "DSCR",
        "Debt Yield", "Equity Required", "Cash-on-Cash",
    ])
    for scenario in scenarios:
        assumptions = scenario.assumptions
        metrics = scenario.metrics
        scenario_sheet.append([
            scenario.scenario_name,
            assumptions.get("gpr_annual"),
            assumptions.get("other_income"),
            assumptions.get("vacancy_rate"),
            assumptions.get("cap_rate"),
            assumptions.get("annual_rate"),
            metrics.get("net_operating_income"),
            metrics.get("implied_value"),
            metrics.get("max_loan"),
            metrics.get("binding_constraint"),
            metrics.get("dscr"),
            metrics.get("debt_yield"),
            metrics.get("equity_required"),
            metrics.get("cash_on_cash"),
        ])
    scenario_sheet.freeze_panes = "A2"
    scenario_sheet.column_dimensions["A"].width = 16
    for column in "BCDEFGHIJKLMN":
        scenario_sheet.column_dimensions[column].width = 20

    source_sheet = workbook.create_sheet("Sources")
    source_sheet.append([
        "Document Kind", "Deal Document ID", "Vault File ID",
        "As Of Date", "Effective Date",
    ])
    for kind, source in _snapshot_sources(source_snapshot):
        source_sheet.append([
            kind,
            source["deal_document_id"],
            source["vault_file_id"],
            source.get("as_of_date"),
            source.get("effective_date"),
        ])
    source_sheet.freeze_panes = "A2"
    source_sheet.column_dimensions["A"].width = 24
    source_sheet.column_dimensions["B"].width = 38
    source_sheet.column_dimensions["C"].width = 38
    source_sheet.column_dimensions["D"].width = 16
    source_sheet.column_dimensions["E"].width = 16
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _snapshot_sources(snapshot):
    for kind in ("rent_roll", "operating_statement"):
        source = snapshot.get(kind)
        if source:
            yield kind, source
    for source in snapshot.get("leases") or []:
        yield "lease", source


def _scale_opex(inputs, factor):
    for key in (
        "opex_taxes", "opex_insurance", "opex_utilities",
        "opex_maintenance", "opex_other", "reserves",
    ):
        inputs[key] *= factor


def _default_warnings(requested):
    defaults = {
        "max_ltv": "65% max LTV",
        "min_dscr": "1.25x minimum DSCR",
        "min_debt_yield": "10% minimum debt yield",
        "amort_years": "20-year amortization",
    }
    return [
        f"Default applied: {label}."
        for key, label in defaults.items() if requested.get(key) is None
    ]


def _value(values, key, default):
    value = values.get(key)
    return default if value is None else value


def _json_numbers(values):
    result = {}
    for key, value in values.items():
        if isinstance(value, Decimal):
            result[key] = str(value)
        elif isinstance(value, float):
            result[key] = round(value, 8)
        else:
            result[key] = value
    return result


def _slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:100]
