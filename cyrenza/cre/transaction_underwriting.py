"""Deterministic underwriting for non-acquisition CRE Deal types.

Each transaction owns its own assumptions and calculations.  This module shares
governance, evidence, scenarios, persistence and workbook mechanics without ever
silently applying acquisition economics to another Deal type.
"""
from __future__ import annotations

import io
import json
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import func, select

from cyrenza.cre.financial_engine import annual_debt_service, debt_yield, dscr, size_loan
from cyrenza.cre.review_validation import (
    admissible_row_clause,
    inadmissible_row_clause,
)
from cyrenza.cre.taxonomy import DEAL_ANALYSIS_TITLES
from cyrenza.cre.transaction_depth import (
    deepen_transaction_analysis,
    depth_contract,
)
from cyrenza.cre.underwriting import UnderwritingExecutionResult, UnderwritingReadinessError
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealReviewTableRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    DealVarianceRow,
    OperatingStatementLineRow,
    PropertyRow,
    RentRollEntryRow,
)
from cyrenza.vault.storage import artifact_storage_receipt

SUPPORTED_TRANSACTION_ENGINES = frozenset({
    "refinance", "debt_placement", "development", "lease_transaction",
    "disposition", "workout", "asset_review",
})

_MONEY = "#,##0"
_PCT = "0.00%"
_RATIO = "0.00x"
_INPUT = PatternFill("solid", start_color="FFF6E6")
_CALC = PatternFill("solid", start_color="EFF6EF")
_HEADER = Font(bold=True)


async def execute_transaction_underwriting(
    session, *, deal: DealRow, user_id: str, requested: dict,
    professional_work_id: str,
) -> UnderwritingExecutionResult:
    if deal.deal_type not in SUPPORTED_TRANSACTION_ENGINES:
        raise ValueError(f"Unsupported deterministic Deal engine: {deal.deal_type}")
    source_snapshot, documents = await _source_snapshot(session, deal)
    native_sources = await _native_source_snapshot(session, deal)
    source_snapshot.update(native_sources)
    readiness = await _readiness(session, deal, documents, requested)
    from cyrenza.cre.work_authority import work_completion_standard
    from cyrenza.models import ProfessionalWorkRow

    authority_work = await session.get(ProfessionalWorkRow,professional_work_id)
    if authority_work is not None and work_completion_standard(authority_work)=="professionally_complete":
        depth=readiness["professional_depth"]
        readiness["checks"].extend({**check,"blocking":True} for check in depth["checks"])
        readiness["ready"]=readiness["ready"] and depth["ready"]
    run = DealUnderwritingRunRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=professional_work_id,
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

    assumptions = await _derive_assumptions(session, deal, documents, requested)
    scenario_inputs = _scenario_inputs(deal.deal_type, assumptions, requested)
    scenarios = [
        DealUnderwritingScenarioRow(
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            underwriting_run_id=run.id,
            scenario_name=name,
            assumptions=_json_numbers(values),
            metrics=_json_numbers(_calculate(deal.deal_type, values)),
        )
        for name, values in scenario_inputs
    ]
    run.assumptions = _json_numbers(assumptions)
    run.metrics = scenarios[0].metrics
    run.warnings = list(readiness["warnings"])
    if not readiness["professional_depth"]["ready"]:
        run.warnings.append("Calculations are a bounded preliminary result; required professional evidence remains incomplete.")
    session.add_all(scenarios)
    await session.flush()
    try:
        artifact = await _persist_workbook(
            session, deal=deal, run=run, scenarios=scenarios,
        )
    # rationale: persist any model-generation or storage failure on the durable run before returning it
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


async def refresh_transaction_workbook_review(session, *, deal, run):
    if not run.model_artifact_id:
        return None
    artifact = await session.get(ArtifactRow, run.model_artifact_id)
    if artifact is None:
        return None
    scenarios = list((await session.scalars(
        select(DealUnderwritingScenarioRow)
        .where(DealUnderwritingScenarioRow.underwriting_run_id == run.id)
        .order_by(DealUnderwritingScenarioRow.scenario_name)
    )).all())
    content = _build_workbook(deal, run, scenarios)
    from cyrenza.vault.storage import store_artifact
    title = f"{deal.name} - {DEAL_ANALYSIS_TITLES[deal.deal_type]}"
    storage_path, download_url = await store_artifact(
        artifact_id=artifact.id,
        filename=f"{_slugify(title)}.xlsx",
        content=content,
        tenant_id=deal.tenant_id,
    )
    artifact.storage_path = storage_path
    artifact.download_url = download_url
    artifact.size_bytes = len(content)
    artifact.metadata_ = {
        **(artifact.metadata_ or {}),
        "underwriting_review": {
            "status": run.review_status,
            "note": run.review_note,
            "reviewed_by_user_id": run.reviewed_by_user_id,
            "reviewed_at": run.reviewed_at.isoformat() if run.reviewed_at else None,
        },
    }
    return artifact


async def _source_snapshot(session, deal):
    requirements_by_deal: dict[str, dict[str, tuple[str, ...]]] = {
        "development": {
            "construction_budget": ("construction_budget",),
        },
        "lease_transaction": {
            "lease_terms": ("lease_proposal", "heads_of_terms", "lease"),
        },
        "workout": {
            "loan_agreement": ("loan_agreement",),
            "operating_statement": ("operating_statement",),
            "appraisal": ("appraisal",),
        },
    }
    requirements = requirements_by_deal.get(deal.deal_type, {
        "rent_roll": ("rent_roll",),
        "operating_statement": ("operating_statement",),
    })
    documents: dict[str, DealDocumentRow | None] = {}
    snapshot: dict[str, Any] = {}
    for requirement, accepted_kinds in requirements.items():
        row = await session.scalar(
            select(DealDocumentRow).where(
                DealDocumentRow.tenant_id == deal.tenant_id,
                DealDocumentRow.deal_id == deal.id,
                DealDocumentRow.document_kind.in_(accepted_kinds),
                DealDocumentRow.extraction_status.in_({"extracted", "not_applicable"}),
            ).order_by(DealDocumentRow.is_primary.desc(), DealDocumentRow.created_at.desc()).limit(1)
        )
        documents[requirement] = row
        if row:
            snapshot[requirement] = {
                "deal_document_id": row.id,
                "vault_file_id": row.vault_file_id,
                "document_kind": row.document_kind,
                "as_of_date": str(row.as_of_date) if row.as_of_date else None,
                "effective_date": str(row.effective_date) if row.effective_date else None,
            }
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
    blocking_issues = int(await session.scalar(
        select(func.count()).select_from(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.tenant_id == deal.tenant_id,
            DealDiligenceIssueRow.deal_id == deal.id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
            DealDiligenceIssueRow.severity.in_({"critical", "high"}),
        )
    ) or 0)
    checks = [
        _check(
            kind, row is not None, True,
            f"An extracted {kind.replace('_', ' ')} is required.",
        )
        for kind, row in documents.items()
    ]
    for table_name in _required_native_tables(deal.deal_type):
        total_rows = int(await session.scalar(
            select(func.count()).select_from(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
            )
        ) or 0)
        review_pending = int(await session.scalar(
            select(func.count()).select_from(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
                inadmissible_row_clause(DealReviewTableRow),
            )
        ) or 0)
        checks.extend([
            _check(
                f"{table_name}_rows", total_rows > 0, True,
                f"The {table_name.replace('-', ' ')} contains no reviewed rows.",
            ),
            _check(
                f"{table_name}_review", review_pending == 0, True,
                f"{review_pending} {table_name.replace('-', ' ')} row(s) require professional review.",
            ),
        ])
    depth_checks = []
    for table_name in _depth_native_tables(deal.deal_type):
        total_rows = int(await session.scalar(
            select(func.count()).select_from(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
            )
        ) or 0)
        review_pending = int(await session.scalar(
            select(func.count()).select_from(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
                inadmissible_row_clause(DealReviewTableRow),
            )
        ) or 0)
        depth_checks.append({
            "name": f"professional_depth:{table_name}",
            "passed": total_rows > 0 and review_pending == 0,
            "blocking": False,
            "detail": (
                None
                if total_rows > 0 and review_pending == 0
                else (
                    f"{table_name} has {total_rows} row(s), with "
                    f"{review_pending} requiring professional review."
                )
            ),
            "row_count": total_rows,
            "review_pending_count": review_pending,
        })
    if deal.deal_type not in {"development", "lease_transaction"}:
        table_specs = (
            ("rent_roll", RentRollEntryRow, documents.get("rent_roll")),
            (
                "operating_statement", OperatingStatementLineRow,
                documents.get("operating_statement"),
            ),
        )
        for name, model, document in table_specs:
            if document is None:
                continue
            total_rows = int(await session.scalar(
                select(func.count()).select_from(model).where(
                    model.tenant_id == deal.tenant_id,
                    model.deal_id == deal.id,
                    model.deal_document_id == document.id,
                )
            ) or 0)
            review_pending = int(await session.scalar(
                select(func.count()).select_from(model).where(
                    model.tenant_id == deal.tenant_id,
                    model.deal_id == deal.id,
                    model.deal_document_id == document.id,
                    inadmissible_row_clause(model),
                )
            ) or 0)
            checks.extend([
                _check(
                    f"{name}_rows", total_rows > 0, True,
                    f"The extracted {name.replace('_', ' ')} contains no normalized rows.",
                ),
                _check(
                    f"{name}_review", review_pending == 0, True,
                    f"{review_pending} {name.replace('_', ' ')} row(s) require professional review.",
                ),
            ])
    available_inputs = await _derive_native_assumptions(
        session, deal, dict(requested),
    )
    required = {
        "refinance": ("annual_rate", "cap_rate", "current_debt_balance"),
        "debt_placement": ("annual_rate", "cap_rate"),
        "development": ("land_cost", "hard_costs", "soft_costs", "stabilized_noi"),
        "lease_transaction": ("rentable_area", "term_months", "base_rent_monthly"),
        "disposition": ("sale_price", "current_debt_balance"),
        "workout": (
            "outstanding_principal", "collateral_value", "current_noi",
            "current_annual_debt_service", "modified_annual_rate",
        ),
        "asset_review": ("cap_rate",),
    }[deal.deal_type]
    for field in required:
        value = available_inputs.get(field)
        permits_zero = field in {
            "current_debt_balance", "land_cost", "current_noi",
            "base_rent_monthly",
        }
        checks.append(_check(
            field,
            value is not None and (
                Decimal(str(value)) >= 0 if permits_zero else Decimal(str(value)) > 0
            ),
            True,
            f"{field.replace('_', ' ').title()} is required for {deal.deal_type.replace('_', ' ')} underwriting.",
        ))
    checks.extend([
        _check(
            "material_variances",
            material_variances == 0 or bool((requested.get("variance_override_reason") or "").strip()),
            True,
            f"{material_variances} material variance(s) remain open; resolve or record an override.",
        ),
        _check(
            "diligence_issues",
            blocking_issues == 0 or bool((requested.get("diligence_override_reason") or "").strip()),
            True,
            f"{blocking_issues} blocking diligence issue(s) remain open; resolve or record an override.",
        ),
    ])
    warnings = []
    if material_variances:
        warnings.append(f"Run includes {material_variances} overridden material variance(s).")
    if blocking_issues:
        warnings.append(f"Run includes {blocking_issues} overridden blocking diligence issue(s).")
    return {
        "engine": deal.deal_type,
        "ready": all(item["passed"] for item in checks if item["blocking"]),
        "checks": checks,
        "open_material_variance_count": material_variances,
        "open_blocking_diligence_issue_count": blocking_issues,
        "warnings": warnings,
        "overrides": {
            "variance": requested.get("variance_override_reason"),
            "diligence": requested.get("diligence_override_reason"),
        },
        "professional_depth": {
            "status": (
                "complete_evidence"
                if all(check["passed"] for check in depth_checks)
                else "limited_evidence"
            ),
            "ready": all(check["passed"] for check in depth_checks),
            "checks": depth_checks,
            "contract": depth_contract(deal.deal_type),
        },
    }


async def _derive_assumptions(session, deal, documents, requested):
    values = {key: _number(value) for key, value in requested.items() if isinstance(value, Decimal)}
    values.update({key: value for key, value in requested.items() if not isinstance(value, Decimal)})
    values = await _derive_native_assumptions(session, deal, values)
    if deal.target_price is not None:
        values.setdefault("target_price", float(deal.target_price))
        if deal.deal_type in {"refinance", "debt_placement"}:
            values.setdefault("requested_loan_amount", float(deal.target_price))
    property_row = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
    if property_row:
        if requested.get("property_value") is not None:
            values.setdefault("property_value", float(requested["property_value"]))
        if property_row.gross_leasable_area:
            values.setdefault("total_area", float(property_row.gross_leasable_area))
    statement = documents.get("operating_statement")
    if statement:
        rows = list((await session.scalars(select(OperatingStatementLineRow).where(
            OperatingStatementLineRow.tenant_id == deal.tenant_id,
            OperatingStatementLineRow.deal_id == deal.id,
            OperatingStatementLineRow.deal_document_id == statement.id,
            admissible_row_clause(OperatingStatementLineRow),
        ))).all())
        noi_rows = [row for row in rows if row.normalized_category == "net_operating_income"]
        noi = sum(
            float(row.normalized_amount if row.normalized_amount is not None else row.amount)
            for row in noi_rows
        )
        if not noi_rows:
            income = sum(
                float(row.normalized_amount if row.normalized_amount is not None else row.amount)
                for row in rows if row.normalized_category in {
                    "rental_income", "recoveries", "parking_income", "other_income",
                }
            )
            rent_document = documents.get("rent_roll")
            if rent_document and not any(row.normalized_category == "rental_income" for row in rows):
                rent_rows = list((await session.scalars(select(RentRollEntryRow).where(
                    RentRollEntryRow.tenant_id == deal.tenant_id,
                    RentRollEntryRow.deal_id == deal.id,
                    RentRollEntryRow.deal_document_id == rent_document.id,
                    admissible_row_clause(RentRollEntryRow),
                ))).all())
                income += sum(
                    float(row.base_rent_annual or 0)
                    for row in rent_rows
                    if row.occupancy_status in {"occupied", "holdover"}
                )
            expenses = sum(
                float(row.normalized_amount if row.normalized_amount is not None else row.amount)
                for row in rows if row.normalized_category in {
                    "property_tax", "insurance", "utilities", "repairs_maintenance",
                    "property_management", "administrative", "security", "cleaning",
                    "landscaping", "reserves", "other_operating_expense",
                }
            )
            noi = income - expenses
        values.setdefault("noi", noi)
    if (
        deal.deal_type in {"refinance", "debt_placement", "asset_review"}
        and not values.get("property_value")
        and values.get("noi")
        and values.get("cap_rate")
    ):
        values["property_value"] = float(values["noi"]) / float(values["cap_rate"])
    return values


async def _native_source_snapshot(session, deal) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for table_name in _depth_native_tables(deal.deal_type):
        rows = list((await session.scalars(
            select(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
                admissible_row_clause(DealReviewTableRow),
            ).order_by(DealReviewTableRow.record_key)
        )).all())
        if not rows:
            continue
        document_ids = sorted({
            row.deal_document_id for row in rows if row.deal_document_id
        })
        sources = []
        for document_id in document_ids:
            document = await session.get(DealDocumentRow, document_id)
            if document is not None:
                sources.append({
                    "deal_document_id": document.id,
                    "vault_file_id": document.vault_file_id,
                    "document_kind": document.document_kind,
                })
        snapshot[f"review_table:{table_name}"] = {
            "table_name": table_name,
            "row_count": len(rows),
            "deal_document_ids": document_ids,
            "row_ids": [row.id for row in rows],
            "sources": sources,
        }
    return snapshot


async def _derive_native_assumptions(session, deal, values):
    mapping: dict[str, tuple[str, dict[str, Any]]] = {
        "development": (
            "development-budget",
            {
                "land_cost": {"land"},
                "hard_costs": {"hard_cost", "hard_costs"},
                "soft_costs": {"soft_cost", "soft_costs"},
                "financing_costs": {"financing", "financing_costs"},
            },
        ),
        "lease_transaction": (
            "lease-proposals",
            {
                "rentable_area": "rentable_area",
                "term_months": "term_months",
                "base_rent_monthly": "base_rent_monthly",
                "annual_escalation_rate": "annual_escalation_rate",
                "free_rent_months": "free_rent_months",
                "tenant_improvement_allowance": "tenant_improvement_allowance",
                "leasing_commission": "leasing_commission",
            },
        ),
        "workout": (
            "debt-terms",
            {
                "outstanding_principal": "loan_amount",
                "modified_annual_rate": "interest_rate",
                "modified_amort_years": "amortisation_years",
            },
        ),
    }
    contract = mapping.get(deal.deal_type)
    if contract:
        table_name, field_mapping = contract
        rows = list((await session.scalars(
            select(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
                admissible_row_clause(DealReviewTableRow),
            ).order_by(DealReviewTableRow.record_key)
        )).all())
        if deal.deal_type == "development":
            for target, categories in field_mapping.items():
                total = sum(
                    float((row.values or {}).get("revised_budget") or 0)
                    for row in rows
                    if str((row.values or {}).get("category") or "")
                    .strip().lower().replace(" ", "_") in categories
                )
                if total:
                    values.setdefault(target, total)
        elif rows:
            source = rows[0].values or {}
            for target, source_key in field_mapping.items():
                if source.get(source_key) is not None:
                    values.setdefault(target, source[source_key])
    professional_inputs: dict[str, list[dict[str, Any]]] = {}
    for table_name in _depth_native_tables(deal.deal_type):
        rows = list((await session.scalars(
            select(DealReviewTableRow).where(
                DealReviewTableRow.tenant_id == deal.tenant_id,
                DealReviewTableRow.deal_id == deal.id,
                DealReviewTableRow.table_name == table_name,
                admissible_row_clause(DealReviewTableRow),
            ).order_by(DealReviewTableRow.record_key)
        )).all())
        if rows:
            professional_inputs[table_name] = [
                {"record_key": row.record_key, **dict(row.values or {})}
                for row in rows
            ]
    if professional_inputs:
        values["professional_inputs"] = professional_inputs
    return values


def _required_native_tables(deal_type: str) -> tuple[str, ...]:
    return {
        "development": ("development-budget",),
        "lease_transaction": ("lease-proposals",),
        "workout": ("debt-terms",),
    }.get(deal_type, ())


def _depth_native_tables(deal_type: str) -> tuple[str, ...]:
    return tuple(depth_contract(deal_type)["review_tables"])


def _scenario_inputs(deal_type, base, requested):
    downside = dict(base)
    upside = dict(base)
    if deal_type in {"refinance", "debt_placement", "asset_review"}:
        downside["noi"] = float(base.get("noi", 0)) * (1 - float(requested.get("downside_rent_delta", 0.10)))
        downside["cap_rate"] = float(base["cap_rate"]) + float(requested.get("downside_cap_delta", 0.005))
        upside["noi"] = float(base.get("noi", 0)) * (1 + float(requested.get("upside_rent_delta", 0.05)))
        upside["cap_rate"] = max(0.0001, float(base["cap_rate"]) - float(requested.get("upside_cap_delta", 0.0025)))
        if deal_type in {"refinance", "debt_placement"}:
            downside["annual_rate"] = float(base["annual_rate"]) + float(requested.get("downside_rate_delta", 0.01))
            upside["annual_rate"] = max(0.0001, float(base["annual_rate"]) - float(requested.get("upside_rate_delta", 0.005)))
    elif deal_type == "development":
        downside["hard_costs"] = float(base["hard_costs"]) * 1.10
        downside["soft_costs"] = float(base["soft_costs"]) * 1.10
        downside["stabilized_noi"] = float(base["stabilized_noi"]) * 0.90
        upside["hard_costs"] = float(base["hard_costs"]) * 0.975
        upside["soft_costs"] = float(base["soft_costs"]) * 0.975
        upside["stabilized_noi"] = float(base["stabilized_noi"]) * 1.05
    elif deal_type == "lease_transaction":
        downside["base_rent_monthly"] = float(base["base_rent_monthly"]) * (
            1 - float(requested.get("downside_rent_delta", 0.10))
        )
        downside["tenant_improvement_allowance"] = float(
            base.get("tenant_improvement_allowance", 0)
        ) * 1.10
        downside["free_rent_months"] = min(
            int(base["term_months"]), int(base.get("free_rent_months", 0)) + 2,
        )
        upside["base_rent_monthly"] = float(base["base_rent_monthly"]) * (
            1 + float(requested.get("upside_rent_delta", 0.05))
        )
        upside["tenant_improvement_allowance"] = float(
            base.get("tenant_improvement_allowance", 0)
        ) * 0.95
        upside["free_rent_months"] = max(
            0, int(base.get("free_rent_months", 0)) - 1,
        )
    elif deal_type == "disposition":
        downside["sale_price"] = float(base["sale_price"]) * 0.90
        upside["sale_price"] = float(base["sale_price"]) * 1.05
    elif deal_type == "workout":
        downside["collateral_value"] = float(base["collateral_value"]) * 0.85
        downside["current_noi"] = float(base["current_noi"]) * 0.90
        downside["time_to_recovery_months"] = int(
            base.get("time_to_recovery_months", 18)
        ) + 6
        upside["collateral_value"] = float(base["collateral_value"]) * 1.05
        upside["current_noi"] = float(base["current_noi"]) * 1.05
        upside["time_to_recovery_months"] = max(
            0, int(base.get("time_to_recovery_months", 18)) - 3,
        )
    return [("base", dict(base)), ("downside", downside), ("upside", upside)]


def _calculate_baseline(deal_type, values):
    if deal_type in {"refinance", "debt_placement"}:
        value = float(values.get("property_value") or values.get("target_price") or 0)
        noi = float(values.get("noi") or 0)
        sizing = size_loan(
            value=value, noi=noi,
            max_ltv=float(values.get("max_ltv", 0.65)),
            min_dscr=float(values.get("min_dscr", 1.25)),
            min_debt_yield=float(values.get("min_debt_yield", 0.10)),
            annual_rate=float(values["annual_rate"]),
            amort_years=int(values.get("amort_years", 25)),
            interest_only=bool(values.get("interest_only", False)),
        )
        requested = float(values.get("requested_loan_amount") or sizing.max_loan)
        loan = min(requested, sizing.max_loan)
        debt_service = annual_debt_service(
            loan, float(values["annual_rate"]), int(values.get("amort_years", 25)),
            bool(values.get("interest_only", False)),
        )
        existing = float(values.get("current_debt_balance") or 0)
        fees = loan * float(values.get("origination_fee_rate", 0.01))
        return {
            "net_operating_income": noi,
            "property_value": value,
            "ltv_loan": sizing.ltv_loan,
            "dscr_loan": sizing.dscr_loan,
            "debt_yield_loan": sizing.debt_yield_loan,
            "max_loan": sizing.max_loan,
            "recommended_loan": loan,
            "binding_constraint": sizing.binding_constraint,
            "annual_debt_service": debt_service,
            "actual_ltv": loan / value if value else None,
            "dscr": dscr(noi, debt_service) if debt_service else None,
            "debt_yield": debt_yield(noi, loan) if loan else None,
            "origination_fees": fees,
            "existing_debt_payoff": existing,
            "net_proceeds": loan - existing - fees,
        }
    if deal_type == "development":
        land = float(values["land_cost"])
        hard = float(values["hard_costs"])
        soft = float(values["soft_costs"])
        financing = float(values.get("financing_costs", 0))
        contingency = hard * float(values.get("contingency_rate", 0.05))
        fee = float(values.get("developer_fee", 0))
        total = land + hard + soft + financing + contingency + fee
        stabilized_noi = float(values["stabilized_noi"])
        cap = float(values.get("stabilized_cap_rate") or 0.07)
        value = stabilized_noi / cap
        loan = total * float(values.get("construction_ltc", 0.65))
        area = float(values.get("total_area") or 0)
        return {
            "total_development_cost": total,
            "contingency": contingency,
            "cost_per_area": total / area if area else None,
            "stabilized_noi": stabilized_noi,
            "yield_on_cost": stabilized_noi / total if total else None,
            "stabilized_value": value,
            "development_spread": stabilized_noi / total - cap if total else None,
            "construction_loan": loan,
            "equity_required": total - loan,
            "loan_to_cost": loan / total if total else None,
        }
    if deal_type == "lease_transaction":
        term = int(values["term_months"])
        starting_rent = float(values["base_rent_monthly"])
        escalation = float(values.get("annual_escalation_rate", 0.03))
        free_months = int(values.get("free_rent_months", 0))
        recoveries = float(values.get("recovery_income_monthly", 0))
        operating_cost = float(values.get("landlord_operating_cost_monthly", 0))
        upfront_costs = sum(float(values.get(key, 0)) for key in (
            "tenant_improvement_allowance", "leasing_commission",
            "other_landlord_costs",
        ))
        discount_rate = float(values.get("discount_rate", 0.10))
        monthly_discount = (1 + discount_rate) ** (1 / 12) - 1
        scheduled_rents = [
            starting_rent * ((1 + escalation) ** (month // 12))
            for month in range(term)
        ]
        collected_rents = [
            0 if month < free_months else rent
            for month, rent in enumerate(scheduled_rents)
        ]
        monthly_cash_flows = [
            rent + recoveries - operating_cost for rent in collected_rents
        ]
        gross_contract_rent = sum(scheduled_rents)
        free_rent_value = sum(scheduled_rents[:free_months])
        collected_base_rent = sum(collected_rents)
        net_operating_cash_flow = sum(monthly_cash_flows)
        net_landlord_cash_flow = net_operating_cash_flow - upfront_costs
        present_value = -upfront_costs + sum(
            cash_flow / ((1 + monthly_discount) ** (month + 1))
            for month, cash_flow in enumerate(monthly_cash_flows)
        )
        cumulative = -upfront_costs
        payback_month = None
        for month, cash_flow in enumerate(monthly_cash_flows, start=1):
            cumulative += cash_flow
            if cumulative >= 0:
                payback_month = month
                break
        area = float(values["rentable_area"])
        existing_rent = values.get("existing_base_rent_monthly")
        return {
            "rentable_area": area,
            "term_months": term,
            "gross_contract_rent": gross_contract_rent,
            "free_rent_value": free_rent_value,
            "collected_base_rent": collected_base_rent,
            "total_recoveries": recoveries * term,
            "landlord_operating_cost": operating_cost * term,
            "total_landlord_investment": upfront_costs,
            "net_landlord_cash_flow": net_landlord_cash_flow,
            "net_present_value": present_value,
            "net_effective_rent_monthly": (
                (collected_base_rent - upfront_costs) / term if term else None
            ),
            "net_effective_rent_per_area_monthly": (
                (collected_base_rent - upfront_costs) / term / area
                if term and area else None
            ),
            "payback_month": payback_month,
            "starting_rent_spread": (
                starting_rent / float(existing_rent) - 1
                if existing_rent else None
            ),
        }
    if deal_type == "disposition":
        price = float(values["sale_price"])
        costs = price * float(values.get("sale_cost_rate", 0.02))
        capex = float(values.get("disposition_capex", 0))
        taxes = float(values.get("taxes_on_sale", 0))
        debt = float(values["current_debt_balance"])
        net = price - costs - capex - taxes - debt
        basis = float(values.get("adjusted_cost_basis") or 0)
        noi = float(values.get("noi") or 0)
        return {
            "gross_sale_price": price,
            "sale_costs": costs,
            "disposition_capex": capex,
            "taxes_on_sale": taxes,
            "debt_repayment": debt,
            "net_sale_proceeds": net,
            "gain_on_sale": price - costs - basis if basis else None,
            "exit_cap_rate": noi / price if noi and price else None,
        }
    if deal_type == "workout":
        principal = float(values["outstanding_principal"])
        accrued = float(values.get("accrued_interest", 0))
        exposure = principal + accrued
        collateral = float(values["collateral_value"])
        noi = float(values["current_noi"])
        current_debt_service = float(values["current_annual_debt_service"])
        cash_contribution = float(values.get("borrower_cash_contribution", 0))
        modified_principal = max(0, exposure - cash_contribution)
        modified_rate = float(values["modified_annual_rate"])
        amort_years = int(values.get("modified_amort_years", 25))
        extension_months = int(values.get("extension_months", 24))
        modified_debt_service = annual_debt_service(
            modified_principal, modified_rate, amort_years, False,
        )
        enforcement_gross = min(collateral, exposure)
        enforcement_costs = enforcement_gross * float(
            values.get("enforcement_cost_rate", 0.08)
        )
        recovery_years = float(values.get("time_to_recovery_months", 18)) / 12
        recovery_discount = float(values.get("recovery_discount_rate", 0.12))
        guarantor_recovery = float(values.get("guarantor_recovery", 0))
        enforcement_recovery = (
            (enforcement_gross - enforcement_costs)
            / ((1 + recovery_discount) ** recovery_years)
            + guarantor_recovery
        )
        modification_recovery = cash_contribution + _modification_present_value(
            principal=modified_principal,
            annual_rate=modified_rate,
            amort_years=amort_years,
            extension_months=extension_months,
            discount_rate=recovery_discount,
        )
        preferred = (
            "modification" if modification_recovery >= enforcement_recovery
            else "enforcement"
        )
        preferred_recovery = max(modification_recovery, enforcement_recovery)
        return {
            "total_exposure": exposure,
            "collateral_value": collateral,
            "current_ltv": exposure / collateral if collateral else None,
            "current_dscr": (
                noi / current_debt_service if current_debt_service else None
            ),
            "modified_principal": modified_principal,
            "modified_annual_debt_service": modified_debt_service,
            "modified_dscr": (
                noi / modified_debt_service if modified_debt_service else None
            ),
            "enforcement_gross_recovery": enforcement_gross,
            "enforcement_costs": enforcement_costs,
            "discounted_enforcement_recovery": enforcement_recovery,
            "modification_recovery_value": modification_recovery,
            "preferred_strategy": preferred,
            "preferred_recovery": preferred_recovery,
            "recovery_rate": preferred_recovery / exposure if exposure else None,
            "loss_severity": (
                max(0, exposure - preferred_recovery) / exposure
                if exposure else None
            ),
        }
    noi = float(values.get("noi") or 0)
    cap = float(values["cap_rate"])
    value = noi / cap if noi else 0
    debt = float(values.get("current_debt_balance") or 0)
    return {
        "net_operating_income": noi,
        "implied_value": value,
        "current_debt_balance": debt,
        "net_equity_value": value - debt,
        "going_in_cap_rate": noi / float(values.get("property_value") or value) if noi and (values.get("property_value") or value) else None,
        "hold_value": value,
        "refinance_capacity": max(0, value * float(values.get("max_ltv", 0.65)) - debt),
    }


def _calculate(deal_type, values):
    return deepen_transaction_analysis(
        deal_type,
        values,
        _calculate_baseline(deal_type, values),
    )


async def _persist_workbook(session, *, deal, run, scenarios):
    from cyrenza.vault.storage import store_artifact
    title = f"{deal.name} - {DEAL_ANALYSIS_TITLES[deal.deal_type]}"
    artifact_id = str(uuid.uuid4())
    content = _build_workbook(deal, run, scenarios)
    storage_path, download_url = await store_artifact(
        artifact_id=artifact_id,
        filename=f"{_slugify(title)}.xlsx",
        content=content,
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
        size_bytes=len(content),
        download_url=download_url,
        artifact_type="underwriting_model",
        review_status="not_reviewed",
        metadata_={
            "underwriting_run_id": run.id,
            "storage_receipt": artifact_storage_receipt(),
            "engine": deal.deal_type,
            "deterministic": True,
            "source_snapshot": run.source_snapshot,
            "sheets": ["Assumptions", "Scenario Summary", "Sources", "Review"],
        },
    )
    session.add(artifact)
    await session.flush()
    ordinal = 0
    for kind, source in (run.source_snapshot or {}).items():
        if not isinstance(source, dict):
            continue
        sources = source.get("sources") or (
            [source] if source.get("vault_file_id") else []
        )
        for source_row in sources:
            session.add(ArtifactProvenanceRow(
                artifact_id=artifact.id,
                tenant_id=deal.tenant_id,
                marker_id=(
                    f"deal-source:{source_row['deal_document_id']}:{ordinal}"
                ),
                source_file_id=source_row["vault_file_id"],
                source_type="vault",
                ordinal=ordinal,
                resolution_status="resolved",
                provenance_detail={
                    "claim_key": f"source_snapshot.{kind}",
                    "claim_type": "source",
                    "document_kind": source_row.get("document_kind", kind),
                    "deal_document_id": source_row["deal_document_id"],
                    "underwriting_run_id": run.id,
                },
            ))
            ordinal += 1
    await session.flush()
    return artifact


def _build_workbook(deal, run, scenarios):
    workbook = Workbook()
    assumptions = workbook.active
    if assumptions is None:
        assumptions = workbook.create_sheet("Assumptions")
    assumptions.title = "Assumptions"
    assumptions.append([f"{deal.name} - {DEAL_ANALYSIS_TITLES[deal.deal_type]}"])
    assumptions.append(["Assumption", "Value"])
    for key, value in sorted((run.assumptions or {}).items()):
        assumptions.append([
            key.replace("_", " ").title(),
            json.dumps(value, sort_keys=True, default=str)
            if isinstance(value, (dict, list)) else value,
        ])
        assumptions.cell(assumptions.max_row, 2).fill = _INPUT
    assumptions.column_dimensions["A"].width = 34
    assumptions.column_dimensions["B"].width = 22
    assumptions.freeze_panes = "A3"

    summary = workbook.create_sheet("Scenario Summary")
    metric_keys = sorted({
        key for row in scenarios for key, value in (row.metrics or {}).items()
        if _is_scalar(value)
    })
    summary.append(["Scenario", *[key.replace("_", " ").title() for key in metric_keys]])
    for row in scenarios:
        summary.append([row.scenario_name, *[(row.metrics or {}).get(key) for key in metric_keys]])
        for cell in summary[summary.max_row][1:]:
            cell.fill = _CALC
    summary.freeze_panes = "A2"
    summary.column_dimensions["A"].width = 16
    for column in range(2, len(metric_keys) + 2):
        summary.column_dimensions[summary.cell(1, column).column_letter].width = 22

    sources = workbook.create_sheet("Sources")
    sources.append(["Document Kind", "Deal Document ID", "Vault File ID", "As Of Date", "Effective Date"])
    for kind, source in (run.source_snapshot or {}).items():
        if isinstance(source, dict):
            sources.append([kind, source.get("deal_document_id"), source.get("vault_file_id"), source.get("as_of_date"), source.get("effective_date")])
    sources.freeze_panes = "A2"

    review = workbook.create_sheet("Review")
    review.append(["Underwriting Run", run.id])
    review.append(["Run Status", run.status])
    review.append(["Review Status", run.review_status])
    review.append(["Reviewed By", run.reviewed_by_user_id])
    review.append(["Reviewed At", run.reviewed_at.isoformat() if run.reviewed_at else None])
    review.append(["Review Note", run.review_note])
    review.column_dimensions["A"].width = 24
    review.column_dimensions["B"].width = 72

    base_metrics: dict[str, Any] = next(
        (row.metrics for row in scenarios if row.scenario_name == "base"),
        {},
    ) or {}
    analysis_detail = base_metrics.get("analysis_detail")
    _append_analysis_detail_sheets(
        workbook,
        analysis_detail if isinstance(analysis_detail, dict) else {},
    )

    for sheet in workbook.worksheets:
        for cell in sheet[1]:
            cell.font = _HEADER
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _append_analysis_detail_sheets(workbook, detail: dict[str, Any]) -> None:
    names = {
        "development_monthly": "Development Monthly",
        "budget_reconciliation": "Budget Reconciliation",
        "programme": "Programme",
        "absorption": "Absorption",
        "lender_comparison": "Lender Comparison",
        "lease_proposal_comparison": "Lease Comparison",
        "bid_comparison": "Bid Comparison",
        "realized_return_reconstruction": "Return Reconstruction",
        "recovery_alternatives": "Recovery Alternatives",
        "covenant_position": "Covenant Position",
        "hold_cash_flow": "Hold Cash Flow",
        "alternatives": "Asset Alternatives",
        "actual_vs_budget": "Actual vs Budget",
        "capital_plan": "Capital Plan",
    }
    for key, value in detail.items():
        if key not in names or value is None or value == [] or value == {}:
            continue
        rows = value if isinstance(value, list) else [value]
        if not rows or not all(isinstance(row, dict) for row in rows):
            continue
        columns = sorted({column for row in rows for column in row})
        sheet = workbook.create_sheet(names[key][:31])
        sheet.append([column.replace("_", " ").title() for column in columns])
        for row in rows:
            sheet.append([
                json.dumps(row.get(column), sort_keys=True, default=str)
                if isinstance(row.get(column), (dict, list)) else row.get(column)
                for column in columns
            ])
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            cell.font = _HEADER
        for column in range(1, len(columns) + 1):
            sheet.column_dimensions[sheet.cell(1, column).column_letter].width = 22


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _check(name, passed, blocking, detail):
    return {"name": name, "passed": bool(passed), "blocking": blocking, "detail": None if passed else detail}


def _modification_present_value(
    *, principal: float, annual_rate: float, amort_years: int,
    extension_months: int, discount_rate: float,
) -> float:
    """Present value of extension payments plus the remaining balloon."""
    if principal <= 0:
        return 0
    rate = annual_rate / 12
    discount = (1 + discount_rate) ** (1 / 12) - 1
    periods = max(1, amort_years * 12)
    payment = (
        principal / periods if rate == 0
        else principal * rate / (1 - (1 + rate) ** -periods)
    )
    months = min(max(0, extension_months), periods)
    if rate == 0:
        balloon = max(0, principal - payment * months)
    else:
        balloon = (
            principal * ((1 + rate) ** months)
            - payment * (((1 + rate) ** months - 1) / rate)
        )
    payments_pv = sum(
        payment / ((1 + discount) ** month)
        for month in range(1, months + 1)
    )
    balloon_pv = balloon / ((1 + discount) ** months) if months else balloon
    return payments_pv + balloon_pv


def _number(value):
    return float(value) if isinstance(value, Decimal) else value


def _json_numbers(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: _json_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_numbers(item) for item in value]
    return value


def _slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


__all__ = [
    "SUPPORTED_TRANSACTION_ENGINES",
    "execute_transaction_underwriting",
    "refresh_transaction_workbook_review",
]
