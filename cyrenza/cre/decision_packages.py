"""Investment-committee package generation and decision transitions."""
from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select

from cyrenza.cre.firm_intelligence import capture_decision_intelligence
from cyrenza.cre.precedents import create_underwriting_precedent
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
    PropertyRow,
)


class DecisionPackageConflictError(ValueError):
    pass


@dataclass(frozen=True)
class DecisionPackageResult:
    package: DealDecisionPackageRow
    checkpoints: list[DealApprovalCheckpointRow]
    artifact: ArtifactRow


async def create_decision_package(
    session,
    *,
    deal: DealRow,
    underwriting_run: DealUnderwritingRunRow,
    user_id: str,
    payload: dict,
) -> DecisionPackageResult:
    if underwriting_run.deal_id != deal.id or underwriting_run.status != "completed":
        raise DecisionPackageConflictError(
            "A completed underwriting run for this deal is required",
        )
    scenarios = list((await session.scalars(
        select(DealUnderwritingScenarioRow)
        .where(DealUnderwritingScenarioRow.underwriting_run_id == underwriting_run.id)
        .order_by(DealUnderwritingScenarioRow.scenario_name)
    )).all())
    if {row.scenario_name for row in scenarios} != {"base", "downside", "upside"}:
        raise DecisionPackageConflictError(
            "The underwriting run must contain base, downside, and upside scenarios",
        )
    package = DealDecisionPackageRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        underwriting_run_id=underwriting_run.id,
        status="draft",
        recommendation=payload["recommendation"],
        executive_summary=payload["executive_summary"],
        investment_thesis=payload["investment_thesis"],
        key_risks=payload["key_risks"],
        conditions=payload.get("conditions") or [],
        submitted_by_user_id=user_id,
    )
    session.add(package)
    await session.flush()
    checkpoints = [
        DealApprovalCheckpointRow(
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            decision_package_id=package.id,
            sequence=index,
            name=item["name"],
            required_role=item.get("required_role"),
            assigned_user_id=item.get("assigned_user_id"),
        )
        for index, item in enumerate(payload["checkpoints"], start=1)
    ]
    session.add_all(checkpoints)
    await session.flush()
    try:
        artifact = await _persist_ic_memo(
            session,
            deal=deal,
            package=package,
            underwriting_run=underwriting_run,
            scenarios=scenarios,
            checkpoints=checkpoints,
        )
    # rationale: package generation failures must persist on the durable package audit row
    except Exception as exc:
        package.status = "generation_failed"
        package.error = str(exc)[:1000]
        await session.commit()
        raise
    package.memo_artifact_id = artifact.id
    package.status = "pending_approval"
    package.submitted_at = datetime.now(UTC)
    deal.stage = "committee"
    await session.commit()
    await session.refresh(package)
    return DecisionPackageResult(
        package=package, checkpoints=checkpoints, artifact=artifact,
    )


def record_checkpoint_decision(
    *,
    package: DealDecisionPackageRow,
    checkpoint: DealApprovalCheckpointRow,
    user_id: str,
    decision: str,
    note: str,
    conditions: list[str],
) -> None:
    if package.status not in {"pending_approval", "ready_for_decision"}:
        raise DecisionPackageConflictError("This package is not accepting approvals")
    if checkpoint.assigned_user_id and checkpoint.assigned_user_id != user_id:
        raise PermissionError("This checkpoint is assigned to another user")
    checkpoint.status = decision
    checkpoint.decision_note = note
    checkpoint.conditions = conditions
    checkpoint.decided_by_user_id = user_id
    checkpoint.decided_at = datetime.now(UTC)


def update_package_approval_status(
    package: DealDecisionPackageRow,
    checkpoints: list[DealApprovalCheckpointRow],
) -> None:
    package.status = (
        "ready_for_decision"
        if checkpoints and all(row.status != "pending" for row in checkpoints)
        else "pending_approval"
    )


async def finalize_investment_decision(
    session,
    *,
    deal: DealRow,
    package: DealDecisionPackageRow,
    user_id: str,
    decision: str,
    rationale: str,
    conditions: list[str],
) -> DealInvestmentDecisionRow:
    existing = await session.scalar(
        select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.decision_package_id == package.id,
        )
    )
    if existing is not None:
        raise DecisionPackageConflictError("This package already has a final decision")
    checkpoints = list((await session.scalars(
        select(DealApprovalCheckpointRow)
        .where(DealApprovalCheckpointRow.decision_package_id == package.id)
        .order_by(DealApprovalCheckpointRow.sequence)
    )).all())
    if not checkpoints or any(row.status == "pending" for row in checkpoints):
        raise DecisionPackageConflictError(
            "Every approval checkpoint must be completed before final decision",
        )
    statuses = {row.status for row in checkpoints}
    if "declined" in statuses and decision != "declined":
        raise DecisionPackageConflictError(
            "A declined checkpoint requires a declined final decision",
        )
    if "conditional" in statuses and decision == "approved":
        raise DecisionPackageConflictError(
            "Conditional checkpoints require a conditional or declined final decision",
        )
    required_conditions = {
        condition
        for row in checkpoints if row.status == "conditional"
        for condition in row.conditions
    }
    if decision == "conditional" and not required_conditions.issubset(set(conditions)):
        raise DecisionPackageConflictError(
            "The final decision must carry every checkpoint condition",
        )
    now = datetime.now(UTC)
    row = DealInvestmentDecisionRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        decision_package_id=package.id,
        underwriting_run_id=package.underwriting_run_id,
        decision=decision,
        rationale=rationale,
        conditions=conditions,
        decided_by_user_id=user_id,
        decided_at=now,
    )
    session.add(row)
    await session.flush()
    await create_underwriting_precedent(
        session,
        deal=deal,
        package=package,
        decision=row,
    )
    underwriting = await session.get(
        DealUnderwritingRunRow, package.underwriting_run_id,
    )
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    if underwriting is not None:
        await capture_decision_intelligence(
            session,
            deal=deal,
            property_row=property_row,
            underwriting=underwriting,
            package=package,
            decision=row,
        )
    package.status = decision
    package.finalized_at = now
    deal.stage = {
        "approved": "approved",
        "declined": "declined",
        "conditional": "committee",
    }[decision]
    if package.memo_artifact_id:
        artifact = await session.get(ArtifactRow, package.memo_artifact_id)
        if artifact is not None:
            metadata = dict(artifact.metadata_ or {})
            metadata["final_decision"] = {
                "decision_id": row.id,
                "decision": decision,
                "conditions": conditions,
                "decided_by_user_id": user_id,
                "decided_at": now.isoformat(),
            }
            artifact.metadata_ = metadata
    await session.commit()
    await session.refresh(row)
    return row


async def _persist_ic_memo(
    session,
    *,
    deal,
    package,
    underwriting_run,
    scenarios,
    checkpoints,
):
    from cyrenza.vault.storage import store_artifact

    title = f"{deal.name} - Investment Committee Package"
    artifact_id = str(uuid.uuid4())
    file_bytes = _build_ic_memo(
        title=title,
        deal=deal,
        package=package,
        underwriting_run=underwriting_run,
        scenarios=scenarios,
        checkpoints=checkpoints,
    )
    storage_path, download_url = await store_artifact(
        artifact_id=artifact_id,
        filename=f"{_slugify(title)}.docx",
        content=file_bytes,
        tenant_id=deal.tenant_id,
    )
    artifact = ArtifactRow(
        id=artifact_id,
        tenant_id=deal.tenant_id,
        conversation_id=None,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        title=title,
        format="docx",
        storage_path=storage_path,
        size_bytes=len(file_bytes),
        download_url=download_url,
        artifact_type="cre_investment_memo",
        audience="board",
        review_status="not_reviewed",
        metadata_={
            "decision_package_id": package.id,
            "underwriting_run_id": underwriting_run.id,
            "underwriting_model_artifact_id": underwriting_run.model_artifact_id,
            "source_snapshot": underwriting_run.source_snapshot,
            "recommendation": package.recommendation,
        },
    )
    session.add(artifact)
    await session.flush()
    for ordinal, (kind, source) in enumerate(
        _snapshot_sources(underwriting_run.source_snapshot),
    ):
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
                "decision_package_id": package.id,
                "underwriting_run_id": underwriting_run.id,
            },
        ))
    await session.flush()
    return artifact


def _build_ic_memo(
    *, title, deal, package, underwriting_run, scenarios, checkpoints,
) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    styles = document.styles
    styles["Normal"].font.name = "Aptos"
    styles["Normal"].font.size = Pt(10)
    for heading in ("Title", "Heading 1", "Heading 2"):
        styles[heading].font.name = "Aptos Display"
        styles[heading].font.color.rgb = RGBColor(31, 55, 78)

    heading = document.add_heading(title, 0)
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle = document.add_paragraph(
        f"Investment Committee | {deal.currency} | Run {underwriting_run.id}",
    )
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    document.add_heading("Recommendation", level=1)
    paragraph = document.add_paragraph()
    run = paragraph.add_run(package.recommendation.replace("_", " ").upper())
    run.bold = True
    document.add_paragraph(package.executive_summary)

    scenario_by_name = {row.scenario_name: row for row in scenarios}
    document.add_heading("Underwriting Summary", level=1)
    _add_scenario_table(document, scenario_by_name, deal.currency)
    document.add_paragraph(
        "The live underwriting model is a separate linked XLSX artifact. "
        "This package presents the persisted outputs from the same run assumptions.",
    )

    document.add_heading("Investment Thesis", level=1)
    _add_bullets(document, package.investment_thesis)
    document.add_heading("Key Risks And Mitigants", level=1)
    risk_table = document.add_table(rows=1, cols=3)
    risk_table.style = "Table Grid"
    for cell, text in zip(
        risk_table.rows[0].cells, ("Risk", "Severity", "Mitigant"), strict=True,
    ):
        cell.text = text
    for risk in package.key_risks:
        cells = risk_table.add_row().cells
        cells[0].text = risk["risk"]
        cells[1].text = risk["severity"].title()
        cells[2].text = risk["mitigant"]

    document.add_heading("Conditions Precedent", level=1)
    _add_bullets(document, package.conditions or ["None proposed by the deal team."])
    document.add_heading("Open Review Items", level=1)
    _add_bullets(
        document,
        underwriting_run.warnings or ["No run-level warnings were recorded."],
    )

    document.add_heading("Approval Checkpoints", level=1)
    approval_table = document.add_table(rows=1, cols=4)
    approval_table.style = "Table Grid"
    for cell, text in zip(
        approval_table.rows[0].cells,
        ("Sequence", "Checkpoint", "Required Role", "Status"),
        strict=True,
    ):
        cell.text = text
    for checkpoint in checkpoints:
        cells = approval_table.add_row().cells
        cells[0].text = str(checkpoint.sequence)
        cells[1].text = checkpoint.name
        cells[2].text = checkpoint.required_role or "Any authorized approver"
        cells[3].text = checkpoint.status.title()

    document.add_heading("Sources And Audit Trail", level=1)
    source_table = document.add_table(rows=1, cols=3)
    source_table.style = "Table Grid"
    for cell, text in zip(
        source_table.rows[0].cells,
        ("Document Kind", "Deal Document ID", "Vault File ID"),
        strict=True,
    ):
        cell.text = text
    for kind, source in _snapshot_sources(underwriting_run.source_snapshot):
        cells = source_table.add_row().cells
        cells[0].text = kind.replace("_", " ").title()
        cells[1].text = source["deal_document_id"]
        cells[2].text = source["vault_file_id"]
    document.add_paragraph(
        "This package is decision support. It does not execute or authorize an "
        "investment. Final authority is recorded separately through the approval workflow.",
    )
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _add_scenario_table(document, scenarios, currency):
    table = document.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for cell, text in zip(
        table.rows[0].cells, ("Metric", "Base", "Downside", "Upside"), strict=True,
    ):
        cell.text = text
    metric_labels = (
        ("net_operating_income", "Net Operating Income", "money"),
        ("going_in_cap_rate", "Going-In Cap Rate", "percent"),
        ("implied_value", "Implied Value", "money"),
        ("max_loan", "Maximum Loan", "money"),
        ("binding_constraint", "Binding Constraint", "text"),
        ("dscr", "DSCR", "ratio"),
        ("debt_yield", "Debt Yield", "percent"),
        ("equity_required", "Equity Required", "money"),
        ("cash_on_cash", "Year 1 Cash-on-Cash", "percent"),
    )
    for key, label, kind in metric_labels:
        cells = table.add_row().cells
        cells[0].text = label
        for index, name in enumerate(("base", "downside", "upside"), start=1):
            value = scenarios[name].metrics.get(key)
            cells[index].text = _format_metric(value, kind, currency)


def _format_metric(value, kind, currency):
    if value is None:
        return "N/A"
    if kind == "money":
        return f"{currency} {float(value):,.0f}"
    if kind == "percent":
        return f"{float(value):.2%}"
    if kind == "ratio":
        return f"{float(value):.2f}x"
    return str(value)


def _add_bullets(document, values):
    for value in values:
        document.add_paragraph(str(value), style="List Bullet")


def _snapshot_sources(snapshot):
    for kind in ("rent_roll", "operating_statement"):
        source = snapshot.get(kind)
        if source:
            yield kind, source
    for source in snapshot.get("leases") or []:
        yield "lease", source


def _slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:100]
