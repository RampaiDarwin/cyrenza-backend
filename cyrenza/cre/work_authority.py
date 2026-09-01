"""Independent authority for bounded CRE Professional Work.

This module owns the durable production contract. Deal-scoped APIs remain a
compatibility projection while native production components migrate beneath
this authority one family at a time.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.cre.professional_work import natural_surface
from cyrenza.models import (
    ArtifactRow,
    DealDiligenceIssueRow,
    DealDocumentInterpretationRunRow,
    DealProductionDeliverableRow,
    DealRow,
    DealUnderwritingRunRow,
    DealValuationRunRow,
    LeaseRow,
    ProductionDeliverableVersionRow,
    ProfessionalWorkAcceptanceRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkDocumentInterpretationRunRow,
    ProfessionalWorkEconomicsEventRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkExceptionRow,
    ProfessionalWorkExternalReferenceRow,
    ProfessionalWorkFactRow,
    ProfessionalWorkOutputAcceptanceRow,
    ProfessionalWorkOutputRow,
    ProfessionalWorkRevisionRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
    PropertyRow,
    TabularCellRow,
    TabularCellSourceRow,
    TabularColumnRow,
    TabularRunRow,
    TabularTableRow,
    VaultFileRow,
)
from cyrenza.security.walls import excluded_entities_for_user
from cyrenza.vault.acl import authorized_vault_files

WORK_AUTHORITY_STATUSES = (
    "scoped",
    "in_progress",
    "in_review",
    "returned",
    "accepted",
    "cancelled",
)
WORK_SUBJECT_TYPES = ("deal", "property", "lease", "document", "document_set")
WORK_SUBJECT_FIELDS = {
    "deal": "deal_id",
    "property": "property_id",
    "lease": "lease_id",
    "document": "vault_file_id",
    "document_set": "subject_key",
}
WORK_MUTABLE_TRANSITIONS = {
    "scoped": {"in_progress", "cancelled"},
    "in_progress": {"in_review", "cancelled"},
    "in_review": {"returned", "cancelled"},
    "returned": {"in_progress", "cancelled"},
    "accepted": set(),
    "cancelled": set(),
}
WORK_ECONOMICS_EVENT_TYPES = frozenset(
    {
        "assignment_eligible",
        "assignment_revenue",
        "production_cost",
        "active_production",
        "elapsed_time",
        "system_exception",
        "client_evidence_exception",
        "professional_judgment_exception",
        "customer_review",
        "revision",
        "first_pass_acceptance",
        "output_accepted",
        "material_correction",
        "repeat_delegation",
    }
)
WORK_EXCEPTION_RESPONSIBILITIES = (
    "system_production",
    "client_evidence",
    "professional_judgment",
    "authority",
)
WORK_COMPLETION_STANDARDS = (
    "reviewable_work",
    "professionally_complete",
)


class WorkAuthorityConflictError(ValueError):
    """The mutation conflicts with immutable Work authority."""


class WorkAuthorityNotFoundError(LookupError):
    """The Work or one of its typed references was not found."""


class WorkEvidenceAccessError(PermissionError):
    """The caller cannot see every source needed by the Work representation."""


def validate_responsibility_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    required = ("cyrenza_produces", "client_provides", "client_retains")
    normalized = dict(manifest or {})
    for key in required:
        value = normalized.get(key)
        if not isinstance(value, list) or not any(str(item).strip() for item in value):
            raise ValueError(
                "responsibility_manifest requires non-empty cyrenza_produces, client_provides and client_retains lists",
            )
    completion_standard = str(
        normalized.get("completion_standard") or "reviewable_work",
    ).strip()
    if completion_standard not in WORK_COMPLETION_STANDARDS:
        raise ValueError(
            "responsibility_manifest completion_standard must be reviewable_work "
            "or professionally_complete",
        )
    normalized["completion_standard"] = completion_standard
    return normalized


def work_completion_standard(work: ProfessionalWorkRow) -> str:
    """Return the immutable claim boundary for one bounded assignment.

    Existing records pre-date the explicit field and remain reviewable work.
    They may not be retrospectively counted as professionally complete.
    """

    value = str(
        (work.responsibility_manifest or {}).get("completion_standard")
        or "reviewable_work",
    ).strip()
    return value if value in WORK_COMPLETION_STANDARDS else "reviewable_work"


async def create_work(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    assignment_type: str,
    title: str,
    purpose: str,
    subjects: list[dict[str, str]],
    expected_outputs: list[str],
    responsibility_manifest: dict[str, Any],
    instructions: str | None = None,
    scope: dict[str, Any] | None = None,
    exclusions: list[str] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    external_references: list[dict[str, str | None]] | None = None,
    deal_context_id: str | None = None,
    source_cutoff_at: datetime | None = None,
    due_at: datetime | None = None,
    owner_user_id: str | None = None,
    reviewer_user_id: str | None = None,
    attention_reason: str | None = None,
    next_action: str | None = None,
    caller_role: str = "user",
) -> ProfessionalWorkRow:
    natural_surface(assignment_type)
    if not title.strip() or not purpose.strip():
        raise ValueError("Professional Work requires a title and end purpose")
    if not expected_outputs or not any(str(value).strip() for value in expected_outputs):
        raise ValueError("Professional Work requires at least one declared output")
    if not subjects:
        raise ValueError("Professional Work requires at least one typed subject")
    if due_at and source_cutoff_at and due_at < source_cutoff_at:
        raise ValueError("due_at cannot precede source_cutoff_at")
    responsibility = validate_responsibility_manifest(responsibility_manifest)
    normalized_subjects = _normalize_unique_references(subjects, key="subject_id")
    normalized_evidence = _normalize_unique_references(
        evidence or [],
        key="vault_file_id",
    )
    normalized_external = _normalize_external_references(external_references or [])

    if deal_context_id:
        deal = await _load_workspace_target(
            session,
            model=DealRow,
            target_id=deal_context_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            label="Deal context",
        )
        assert isinstance(deal, DealRow)

    subject_rows = await _validate_subjects(
        session,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        subjects=normalized_subjects,
        deal_context_id=deal_context_id,
    )
    evidence_rows = await _validate_evidence(
        session,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        caller_role=caller_role,
        evidence=normalized_evidence,
    )

    row = ProfessionalWorkRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        deal_context_id=deal_context_id,
        assignment_type=assignment_type,
        title=title.strip(),
        purpose=purpose.strip(),
        instructions=instructions,
        status="scoped",
        scope=dict(scope or {}),
        exclusions=list(exclusions or []),
        expected_outputs=[str(value).strip() for value in expected_outputs if str(value).strip()],
        responsibility_manifest=responsibility,
        source_cutoff_at=source_cutoff_at,
        due_at=due_at,
        owner_user_id=owner_user_id or user_id,
        reviewer_user_id=reviewer_user_id,
        attention_reason=attention_reason,
        next_action=next_action,
        version=1,
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()

    for position, subject in enumerate(subject_rows):
        values: dict[str, Any] = {
            "tenant_id": tenant_id,
            "workspace_id": workspace_id,
            "professional_work_id": row.id,
            "subject_type": subject["subject_type"],
            "role": subject["role"],
            "position": position,
            "created_by_user_id": user_id,
            WORK_SUBJECT_FIELDS[subject["subject_type"]]: subject["subject_id"],
        }
        session.add(ProfessionalWorkSubjectRow(**values))

    for item, file_row in evidence_rows:
        session.add(
            ProfessionalWorkEvidenceRow(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                professional_work_id=row.id,
                vault_file_id=file_row.id,
                vault_file_version=int(file_row.version or 1),
                content_hash=file_row.content_hash,
                role=str(item.get("role") or "supporting"),
                declared_document_kind=(
                    str(item["declared_document_kind"]) if item.get("declared_document_kind") else None
                ),
                as_of_date=item.get("as_of_date"),
                effective_date=item.get("effective_date"),
                admitted_by_user_id=user_id,
            )
        )

    for reference in normalized_external:
        session.add(
            ProfessionalWorkExternalReferenceRow(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                professional_work_id=row.id,
                source_system=str(reference["source_system"]),
                object_type=str(reference["object_type"]),
                external_id=str(reference["external_id"]),
                source_url=reference.get("source_url"),
                created_by_user_id=user_id,
            )
        )

    await session.flush()
    await record_revision(
        session,
        work=row,
        user_id=user_id,
        change_summary="Professional Work scoped",
        change_type="created",
    )
    return row


async def update_work(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    expected_version: int,
    change_summary: str,
    changes: dict[str, Any],
) -> ProfessionalWorkRow:
    await session.refresh(work, with_for_update=True)
    _assert_expected_version(work, expected_version)
    if work.status in {"accepted", "cancelled"}:
        raise WorkAuthorityConflictError(
            "Accepted or cancelled Professional Work cannot be rewritten",
        )
    if work.status == "in_review" and changes != {"status": "cancelled"}:
        raise WorkAuthorityConflictError(
            "Return submitted Work for correction before changing its scope",
        )
    disallowed = {
        "id",
        "tenant_id",
        "workspace_id",
        "deal_context_id",
        "assignment_type",
        "subjects",
        "evidence",
        "responsibility_manifest",
        "version",
        "created_by_user_id",
        "created_at",
        "accepted_at",
    }
    if disallowed.intersection(changes):
        raise WorkAuthorityConflictError(
            "Subjects, evidence, assignment type and responsibility boundaries require a deliberate revision operation",
        )
    next_status = changes.get("status")
    if next_status is not None:
        if next_status not in WORK_AUTHORITY_STATUSES:
            raise ValueError(f"Unsupported Professional Work status: {next_status}")
        if next_status != work.status and next_status not in WORK_MUTABLE_TRANSITIONS[work.status]:
            raise WorkAuthorityConflictError(
                f"Professional Work cannot move from {work.status} to {next_status}",
            )
        if next_status == "in_review":
            raise WorkAuthorityConflictError("Use the submission action to enter review")
        if next_status == "returned":
            raise WorkAuthorityConflictError("Only a review decision may return Work")
    next_due_at = changes.get("due_at", work.due_at)
    next_source_cutoff = changes.get("source_cutoff_at", work.source_cutoff_at)
    if next_due_at and next_source_cutoff and next_due_at < next_source_cutoff:
        raise ValueError("due_at cannot precede source_cutoff_at")
    for field_name, value in changes.items():
        setattr(work, field_name, value)
    now = datetime.now(UTC)
    if next_status == "in_progress" and work.started_at is None:
        work.started_at = now
    if next_status == "cancelled":
        work.cancelled_at = now
    work.version += 1
    await session.flush()
    await record_revision(
        session,
        work=work,
        user_id=user_id,
        change_summary=change_summary,
        change_type="status" if next_status else "revision",
    )
    return work


async def submit_work(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    expected_version: int,
    note: str,
) -> ProfessionalWorkRow:
    await session.refresh(work, with_for_update=True)
    _assert_expected_version(work, expected_version)
    if work.status not in {"in_progress", "returned"}:
        raise WorkAuthorityConflictError(
            "Only in-progress or returned Professional Work can be submitted",
        )
    if not note.strip():
        raise ValueError("Submission requires a review note")
    blocking = await list_work_exceptions(
        session,
        work=work,
        status="open",
        blocking=True,
    )
    if blocking:
        raise WorkAuthorityConflictError(
            "Professional Work has unresolved blocking exceptions",
        )
    readiness = await work_submission_readiness(session, work=work)
    if not readiness["ready"]:
        raise WorkAuthorityConflictError(
            "Professional Work is not ready for review: " + "; ".join(readiness["blocking_reasons"]),
        )
    work.status = "in_review"
    work.submitted_at = datetime.now(UTC)
    work.version += 1
    await session.flush()
    await record_revision(
        session,
        work=work,
        user_id=user_id,
        change_summary=note.strip(),
        change_type="submitted",
    )
    return work


async def decide_work_acceptance(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    expected_version: int,
    decision: str,
    note: str,
    unresolved_material_matters: list[Any],
    reviewer_role: str,
    authority_source: str,
) -> ProfessionalWorkAcceptanceRow:
    await session.refresh(work, with_for_update=True)
    _assert_expected_version(work, expected_version)
    if work.status != "in_review":
        raise WorkAuthorityConflictError("Professional Work is not awaiting review")
    if decision not in {"accepted", "returned"}:
        raise ValueError("Work review decision must be accepted or returned")
    if not note.strip() or not reviewer_role.strip() or not authority_source.strip():
        raise ValueError("Work review requires a note, reviewer role and authority source")
    if decision == "accepted" and any(
        isinstance(item, dict) and bool(item.get("blocking")) for item in unresolved_material_matters
    ):
        raise WorkAuthorityConflictError(
            "Professional Work with unresolved blocking matters cannot be accepted",
        )
    if decision == "accepted" and await list_work_exceptions(
        session,
        work=work,
        status="open",
        blocking=True,
    ):
        raise WorkAuthorityConflictError(
            "Professional Work with unresolved blocking exceptions cannot be accepted",
        )
    prior = await session.scalar(
        select(ProfessionalWorkAcceptanceRow.id).where(
            ProfessionalWorkAcceptanceRow.professional_work_id == work.id,
            ProfessionalWorkAcceptanceRow.work_version == work.version,
        )
    )
    if prior is not None:
        raise WorkAuthorityConflictError(
            "This Professional Work version already has a review decision",
        )
    revision = await session.scalar(
        select(ProfessionalWorkRevisionRow).where(
            ProfessionalWorkRevisionRow.professional_work_id == work.id,
            ProfessionalWorkRevisionRow.version == work.version,
        )
    )
    if revision is None:
        raise WorkAuthorityConflictError("The submitted Work revision is unavailable")
    if decision == "accepted":
        readiness = await work_submission_readiness(session, work=work)
        if not readiness["ready"]:
            raise WorkAuthorityConflictError(
                "Professional Work is no longer ready for acceptance: " + "; ".join(readiness["blocking_reasons"]),
            )
        submitted_basis = (revision.snapshot or {}).get("production_basis")
        if submitted_basis != await capture_work_production_basis(session, work=work):
            raise WorkAuthorityConflictError(
                "Professional Work production changed since submission; return it "
                "for correction and submit the updated work for review",
            )
    now = datetime.now(UTC)
    acceptance = ProfessionalWorkAcceptanceRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        work_revision_id=revision.id,
        work_version=work.version,
        decision=decision,
        note=note.strip(),
        unresolved_material_matters=list(unresolved_material_matters),
        responsibility_manifest=dict(work.responsibility_manifest or {}),
        reviewed_by_user_id=user_id,
        reviewer_role=reviewer_role.strip(),
        authority_source=authority_source.strip(),
        decided_at=now,
    )
    session.add(acceptance)
    work.status = decision
    if decision == "accepted":
        work.accepted_at = now
        await _apply_accepted_work_component_review(
            session,
            work=work,
            user_id=user_id,
            reviewer_role=reviewer_role,
            note=note,
            revision=revision,
        )
    await session.flush()
    return acceptance


async def _apply_accepted_work_component_review(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    reviewer_role: str,
    note: str,
    revision: ProfessionalWorkRevisionRow,
) -> None:
    """Bind Work review to output readiness without accepting the output.

    The bounded Work decision establishes that the professional reviewed the
    production body. A separate authenticated output-acceptance action remains
    mandatory for every exact deliverable version.
    """

    from cyrenza.cre.production import complete_evaluation, create_evaluation
    from cyrenza.models import DeliverableEvaluationRow

    versions = revision.snapshot["production_basis"]["deliverable_versions"]
    for pinned in versions:
        deliverable = await session.get(
            DealProductionDeliverableRow,
            pinned["deliverable_id"],
        )
        if deliverable is None or deliverable.status == "accepted":
            continue
        version = await session.get(
            ProductionDeliverableVersionRow,
            pinned["version_id"],
        )
        if version is None or version.status in {
            "accepted",
            "accepted_with_exceptions",
            "rejected",
        }:
            continue
        passed_review = await session.scalar(
            select(DeliverableEvaluationRow.id).where(
                DeliverableEvaluationRow.deliverable_version_id == version.id,
                DeliverableEvaluationRow.evaluation_type == "professional_judgment",
                DeliverableEvaluationRow.status == "passed",
            )
        )
        if passed_review is None:
            evaluation = await create_evaluation(
                session,
                version=version,
                evaluation_type="professional_judgment",
                evaluator_type="human",
                evaluator_id=user_id,
                user_id=user_id,
            )
            await complete_evaluation(
                session,
                evaluation=evaluation,
                status="passed",
                summary=note.strip(),
                metrics={
                    "professional_work_id": work.id,
                    "work_version": work.version,
                    "reviewer_role": reviewer_role.strip(),
                },
            )
        version.status = "ready_for_acceptance"
        deliverable.status = "ready_for_acceptance"
    await session.flush()


async def begin_correction(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    expected_version: int,
    reason: str,
) -> ProfessionalWorkRow:
    await session.refresh(work, with_for_update=True)
    _assert_expected_version(work, expected_version)
    if work.status not in {"accepted", "returned"}:
        raise WorkAuthorityConflictError(
            "Correction may begin only from accepted or returned Professional Work",
        )
    if not reason.strip():
        raise ValueError("Correction requires a reason")
    superseded_version = work.version if work.status == "accepted" else None
    work.status = "in_progress"
    work.accepted_at = None
    work.submitted_at = None
    work.version += 1
    await session.flush()
    await record_revision(
        session,
        work=work,
        user_id=user_id,
        change_summary=reason.strip(),
        change_type="correction",
        supersedes_accepted_version=superseded_version,
    )
    return work


async def admit_evidence(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    caller_role: str,
    vault_file_id: str,
    role: str,
    reason: str,
    declared_document_kind: str | None = None,
    as_of_date: date | None = None,
    effective_date: date | None = None,
) -> ProfessionalWorkEvidenceRow:
    await session.refresh(work, with_for_update=True)
    if work.status not in {"scoped", "in_progress", "returned"}:
        raise WorkAuthorityConflictError(
            "Evidence cannot be changed while Work is in review, accepted or cancelled",
        )
    validated = await _validate_evidence(
        session,
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        user_id=user_id,
        caller_role=caller_role,
        evidence=[
            {
                "vault_file_id": vault_file_id,
                "role": role,
                "declared_document_kind": declared_document_kind,
                "as_of_date": as_of_date,
                "effective_date": effective_date,
            }
        ],
    )
    item, file_row = validated[0]
    existing = await session.scalar(
        select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work.id,
            ProfessionalWorkEvidenceRow.vault_file_id == file_row.id,
            ProfessionalWorkEvidenceRow.vault_file_version == int(file_row.version or 1),
        )
    )
    if existing is not None:
        return existing
    row = ProfessionalWorkEvidenceRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        vault_file_id=file_row.id,
        vault_file_version=int(file_row.version or 1),
        content_hash=file_row.content_hash,
        role=str(item.get("role") or "supporting"),
        declared_document_kind=declared_document_kind,
        as_of_date=as_of_date,
        effective_date=effective_date,
        admitted_by_user_id=user_id,
    )
    session.add(row)
    work.version += 1
    await session.flush()
    await record_revision(
        session,
        work=work,
        user_id=user_id,
        change_summary=reason.strip() or "Evidence admitted",
        change_type="evidence_admitted",
    )
    return row


async def upsert_work_exception(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    exception_key: str,
    category: str,
    responsibility: str,
    severity: str,
    blocking: bool,
    title: str,
    detail: str,
    context: dict[str, Any] | None = None,
    assigned_user_id: str | None = None,
    source_exception_id: str | None = None,
    status: str = "open",
    resolution: str | None = None,
    resolved_by_user_id: str | None = None,
    resolved_at: datetime | None = None,
) -> ProfessionalWorkExceptionRow:
    if responsibility not in WORK_EXCEPTION_RESPONSIBILITIES:
        raise ValueError(f"Unsupported Work exception responsibility: {responsibility}")
    if status not in {"open", "resolved", "accepted"}:
        raise ValueError(f"Unsupported Work exception status: {status}")
    if status == "accepted" and blocking:
        raise WorkAuthorityConflictError(
            "A blocking Work exception cannot be accepted without resolution",
        )
    row = await session.scalar(
        select(ProfessionalWorkExceptionRow).where(
            ProfessionalWorkExceptionRow.professional_work_id == work.id,
            ProfessionalWorkExceptionRow.exception_key == exception_key,
        )
    )
    if row is None:
        row = ProfessionalWorkExceptionRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_id=work.id,
            exception_key=exception_key,
            category=category,
            responsibility=responsibility,
            severity=severity,
            blocking=blocking,
            title=title,
            detail=detail,
        )
        session.add(row)
    row.source_exception_id = source_exception_id
    row.category = category
    row.responsibility = responsibility
    row.severity = severity
    row.blocking = blocking
    row.status = status
    row.title = title
    row.detail = detail
    row.context = dict(context or {})
    row.assigned_user_id = assigned_user_id
    row.resolution = resolution
    row.resolved_by_user_id = resolved_by_user_id
    row.resolved_at = resolved_at
    await session.flush()
    return row


async def resolve_work_exception(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    exception: ProfessionalWorkExceptionRow,
    user_id: str | None,
    decision: str,
    resolution: str,
    system_resolution: bool = False,
) -> ProfessionalWorkExceptionRow:
    if exception.professional_work_id != work.id:
        raise WorkAuthorityNotFoundError("Professional Work exception not found")
    if exception.status != "open":
        raise WorkAuthorityConflictError("Professional Work exception is no longer open")
    if decision not in {"resolved", "accepted"}:
        raise ValueError("Exception decision must be resolved or accepted")
    if not resolution.strip():
        raise ValueError("Exception resolution requires a reason")
    if exception.responsibility == "system_production" and not system_resolution:
        raise WorkAuthorityConflictError(
            "System-production exceptions must be fixed by the product or fail explicitly",
        )
    if decision == "accepted" and exception.blocking:
        raise WorkAuthorityConflictError(
            "Blocking exceptions must be resolved before Work can continue",
        )
    if decision == "accepted" and exception.responsibility == "system_production":
        raise WorkAuthorityConflictError(
            "System-production failures cannot be accepted by the client",
        )
    exception.status = decision
    exception.resolution = resolution.strip()
    exception.resolved_by_user_id = user_id
    exception.resolved_at = datetime.now(UTC)
    await session.flush()
    return exception


async def create_work_output(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    artifact: ArtifactRow,
    user_id: str,
    produced_by: str,
    production_metadata: dict[str, Any] | None = None,
    submit_for_review: bool = False,
) -> ProfessionalWorkOutputRow:
    await session.refresh(work, with_for_update=True)
    if work.status in {"in_review", "accepted", "cancelled"}:
        raise WorkAuthorityConflictError(
            "Professional Work cannot receive a new output in its current state",
        )
    if (
        artifact.tenant_id != work.tenant_id
        or artifact.workspace_id != work.workspace_id
        or artifact.deleted_at is not None
    ):
        raise WorkAuthorityNotFoundError(
            "Output artifact does not belong to this Professional Work workspace",
        )
    if artifact.deal_id and artifact.deal_id != work.deal_context_id:
        raise WorkAuthorityConflictError(
            "Output artifact belongs to another Deal context",
        )
    existing = await session.scalar(
        select(ProfessionalWorkOutputRow).where(
            ProfessionalWorkOutputRow.professional_work_id == work.id,
            ProfessionalWorkOutputRow.artifact_id == artifact.id,
            ProfessionalWorkOutputRow.artifact_version == int(artifact.version or 1),
        )
    )
    if existing is not None:
        return existing
    evidence = await list_evidence(session, work=work)
    now = datetime.now(UTC)
    output = ProfessionalWorkOutputRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        artifact_id=artifact.id,
        artifact_version=int(artifact.version or 1),
        title=artifact.title,
        format=artifact.format,
        status="in_review" if submit_for_review else "draft",
        source_snapshot=_json_snapshot_value(
            {
                "work_version": work.version,
                "source_cutoff_at": _iso(work.source_cutoff_at),
                "evidence": [serialize_evidence(item) for item in evidence],
            }
        ),
        production_metadata=dict(production_metadata or {}),
        produced_by=produced_by,
        created_by_user_id=user_id,
        submitted_at=now if submit_for_review else None,
    )
    session.add(output)
    await session.flush()
    session.add(
        ProfessionalWorkComponentRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_id=work.id,
            component_type="work_output",
            work_output_id=output.id,
            role="output",
            created_by_user_id=user_id,
        )
    )
    artifact.metadata_ = {
        **dict(artifact.metadata_ or {}),
        "material_state": "authoritative_professional_work",
        "authoritative_professional_work_id": work.id,
        "professional_work_output_id": output.id,
    }
    if work.status in {"scoped", "returned"}:
        await update_work(
            session,
            work=work,
            user_id=user_id,
            expected_version=work.version,
            change_summary="Professional output production began",
            changes={"status": "in_progress"},
        )
    await session.flush()
    return output


async def submit_work_output(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    output: ProfessionalWorkOutputRow,
    user_id: str,
) -> ProfessionalWorkOutputRow:
    if output.professional_work_id != work.id:
        raise WorkAuthorityNotFoundError("Professional Work output not found")
    if output.status != "draft":
        raise WorkAuthorityConflictError("Only a draft output can be submitted")
    output.status = "in_review"
    output.submitted_at = datetime.now(UTC)
    await session.flush()
    return output


async def decide_work_output(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    output: ProfessionalWorkOutputRow,
    user_id: str,
    decision: str,
    note: str,
    reviewer_role: str,
    authority_source: str,
) -> ProfessionalWorkOutputAcceptanceRow:
    if output.professional_work_id != work.id:
        raise WorkAuthorityNotFoundError("Professional Work output not found")
    if output.status != "in_review":
        raise WorkAuthorityConflictError("Professional Work output is not in review")
    if decision not in {"accepted", "returned"}:
        raise ValueError("Output decision must be accepted or returned")
    if not note.strip() or not reviewer_role.strip() or not authority_source.strip():
        raise ValueError("Output review requires a note, reviewer role and authority source")
    existing = await session.scalar(
        select(ProfessionalWorkOutputAcceptanceRow).where(
            ProfessionalWorkOutputAcceptanceRow.professional_work_output_id == output.id,
        )
    )
    if existing is not None:
        raise WorkAuthorityConflictError("This output already has a review decision")
    now = datetime.now(UTC)
    acceptance = ProfessionalWorkOutputAcceptanceRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_output_id=output.id,
        decision=decision,
        note=note.strip(),
        reviewed_by_user_id=user_id,
        reviewer_role=reviewer_role.strip(),
        authority_source=authority_source.strip(),
        decided_at=now,
    )
    session.add(acceptance)
    output.status = decision
    await session.flush()
    return acceptance


async def list_work_outputs(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> list[ProfessionalWorkOutputRow]:
    return list(
        (
            await session.scalars(
                select(ProfessionalWorkOutputRow)
                .where(ProfessionalWorkOutputRow.professional_work_id == work.id)
                .order_by(ProfessionalWorkOutputRow.created_at)
            )
        ).all()
    )


async def work_submission_readiness(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> dict[str, Any]:
    """Evaluate whether authoritative Work contains reviewable production."""

    completion_standard = work_completion_standard(work)
    requires_professional_completion = completion_standard == "professionally_complete"
    components = list(
        (
            await session.scalars(
                select(ProfessionalWorkComponentRow).where(
                    ProfessionalWorkComponentRow.professional_work_id == work.id,
                )
            )
        ).all()
    )
    fact_count = int(
        await session.scalar(
            select(func.count())
            .select_from(ProfessionalWorkFactRow)
            .where(
                ProfessionalWorkFactRow.professional_work_id == work.id,
                ProfessionalWorkFactRow.is_current.is_(True),
            )
        )
        or 0
    )
    reviewable_units = fact_count
    blocking_reasons: list[str] = []

    for component in components:
        reason = await _component_submission_blocker(
            session,
            component=component,
            require_professional_completion=requires_professional_completion,
        )
        if reason:
            blocking_reasons.append(reason)
        else:
            reviewable_units += 1
    if reviewable_units == 0 and not blocking_reasons:
        blocking_reasons.append(
            "no source-connected facts, reviewed components or reviewable outputs exist",
        )
    return {
        "ready": reviewable_units > 0 and not blocking_reasons,
        "reviewable_unit_count": reviewable_units,
        "current_fact_count": fact_count,
        "component_count": len(components),
        "completion_standard": completion_standard,
        "blocking_reasons": blocking_reasons,
    }


async def _component_submission_blocker(
    session: AsyncSession,
    *,
    component: ProfessionalWorkComponentRow,
    require_professional_completion: bool = False,
) -> str | None:
    if component.work_document_interpretation_run_id:
        work_interpretation = await session.get(
            ProfessionalWorkDocumentInterpretationRunRow,
            component.work_document_interpretation_run_id,
        )
        return (
            None
            if work_interpretation is not None and work_interpretation.status == "completed"
            else ("document interpretation is not complete")
        )
    if component.document_interpretation_run_id:
        deal_interpretation = await session.get(
            DealDocumentInterpretationRunRow,
            component.document_interpretation_run_id,
        )
        return (
            None
            if deal_interpretation is not None and deal_interpretation.status == "completed"
            else ("Deal document interpretation is not complete")
        )
    if component.tabular_id:
        tabular_review = await session.get(TabularTableRow, component.tabular_id)
        active_run = await session.scalar(
            select(TabularRunRow.id)
            .where(
                TabularRunRow.tabular_id == component.tabular_id,
                TabularRunRow.status.in_({"queued", "running"}),
            )
            .limit(1)
        )
        if active_run is not None:
            return "a Tabular schedule is still executing"
        if tabular_review is not None and tabular_review.accepted_at is not None:
            from cyrenza.cre.tabular import build_tabular_output_context

            snapshot = await build_tabular_output_context(session, tabular_review)
            if not snapshot["production_ready"]:
                return "a Tabular schedule has changed or contains unresolved evidence exceptions"
        return (
            None
            if tabular_review is not None and tabular_review.accepted_at is not None
            else ("a Tabular schedule has not been accepted")
        )
    if component.analysis_run_id:
        analysis_run = await session.get(DealUnderwritingRunRow, component.analysis_run_id)
        if not (
            analysis_run is not None
            and analysis_run.status == "completed"
            and analysis_run.review_status == "approved"
        ):
            return "an Analysis run has not been approved"
        if require_professional_completion:
            depth = dict((analysis_run.readiness or {}).get("professional_depth") or {})
            if depth.get("ready") is not True:
                return (
                    "the Analysis run has limited or unproven professional depth; "
                    "complete its required CRE evidence before claiming professional completion"
                )
        return None
    if component.valuation_run_id:
        valuation_run = await session.get(DealValuationRunRow, component.valuation_run_id)
        return (
            None
            if (
                valuation_run is not None
                and valuation_run.status == "completed"
                and valuation_run.review_status == "approved"
            )
            else "a valuation run has not been approved"
        )
    if component.diligence_issue_id:
        diligence_issue = await session.get(DealDiligenceIssueRow, component.diligence_issue_id)
        return (
            None
            if diligence_issue is not None
            and diligence_issue.status
            in {
                "resolved",
                "accepted_risk",
                "closed",
                "dismissed",
            }
            else "a material diligence matter remains open"
        )
    if component.deliverable_id:
        deliverable = await session.get(
            DealProductionDeliverableRow,
            component.deliverable_id,
        )
        return (
            None
            if deliverable is not None
            and deliverable.status
            in {
                "in_review",
                "ready_for_acceptance",
                "accepted",
            }
            else "a professional output is not ready for review"
        )
    if component.work_output_id:
        work_output = await session.get(ProfessionalWorkOutputRow, component.work_output_id)
        return (
            None
            if work_output is not None
            and work_output.status
            in {
                "in_review",
                "accepted",
            }
            else "a Professional Work output is not ready for review"
        )
    return "a Professional Work component is unavailable"


async def record_economics_event(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str | None,
    event_type: str,
    quantity: Decimal | None,
    unit: str | None,
    amount: Decimal | None,
    currency: str | None,
    metadata: dict[str, Any],
    occurred_at: datetime,
) -> ProfessionalWorkEconomicsEventRow:
    if event_type not in WORK_ECONOMICS_EVENT_TYPES:
        raise ValueError(f"Unsupported Professional Work economics event: {event_type}")
    if (amount is None) != (currency is None):
        raise ValueError("amount and currency must be supplied together")
    if quantity is not None and not unit:
        raise ValueError("quantity requires a unit")
    row = ProfessionalWorkEconomicsEventRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        event_type=event_type,
        quantity=quantity,
        unit=unit,
        amount=amount,
        currency=currency.upper() if currency else None,
        metadata_=dict(metadata or {}),
        occurred_at=occurred_at,
        recorded_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def get_authorized_work(
    session: AsyncSession,
    *,
    work_id: str,
    tenant_id: str,
    user_id: str,
    caller_role: str,
    require_all_evidence: bool = True,
) -> ProfessionalWorkRow:
    work = await session.get(ProfessionalWorkRow, work_id)
    if work is None or work.tenant_id != tenant_id:
        raise WorkAuthorityNotFoundError("Professional Work not found")
    await assert_subject_entitlement(
        session,
        work=work,
        user_id=user_id,
    )
    if require_all_evidence:
        await assert_evidence_entitlement(
            session,
            work=work,
            user_id=user_id,
            caller_role=caller_role,
        )
    return work


async def assert_subject_entitlement(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
) -> None:
    """Re-evaluate subject access whenever Work is read.

    Walls can be created or changed after an assignment was established. Work
    therefore cannot rely on creation-time validation: its title, synthesis,
    tables and outputs are all derived representations of the subject.
    """
    subjects = await list_subjects(session, work=work)
    excluded = await excluded_entities_for_user(
        user_id=user_id,
        tenant_id=work.tenant_id,
        db=session,
    )
    subject_references = [serialize_subject(subject) for subject in subjects]
    document_ids = [
        str(subject["subject_id"])
        for subject in subject_references
        if subject["subject_type"] == "document"
    ]
    if document_ids:
        authorized = await authorized_vault_files(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            user_id=user_id,
            db=session,
            requested_ids=document_ids,
            latest_only=False,
        )
        if {str(row.id) for row in authorized} != set(document_ids):
            raise WorkEvidenceAccessError(
                "Professional Work concerns a document you are not authorized to access",
            )
    for subject in subject_references:
        if subject["subject_type"] == "document_set":
            continue
        if (str(subject["subject_type"]), str(subject["subject_id"])) in excluded:
            raise WorkEvidenceAccessError(
                "Professional Work concerns a subject hidden by an ethical wall",
            )
    if work.deal_context_id and ("deal", str(work.deal_context_id)) in excluded:
        raise WorkEvidenceAccessError(
            "Professional Work belongs to a Deal hidden by an ethical wall",
        )


async def assert_evidence_entitlement(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    caller_role: str,
) -> None:
    # Retained in the service signature for compatibility with callers that
    # already resolve a role. Ethical walls are never role-bypassable here.
    del caller_role
    links = list(
        (
            await session.scalars(
                select(ProfessionalWorkEvidenceRow).where(
                    ProfessionalWorkEvidenceRow.professional_work_id == work.id,
                )
            )
        ).all()
    )
    requested_ids = [str(link.vault_file_id) for link in links]
    authorized = await authorized_vault_files(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        user_id=user_id,
        db=session,
        requested_ids=requested_ids,
        latest_only=False,
    )
    if {str(row.id) for row in authorized} != set(requested_ids):
        raise WorkEvidenceAccessError(
            "Professional Work contains evidence you are not authorized to access",
        )

async def list_subjects(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> list[ProfessionalWorkSubjectRow]:
    return list(
        (
            await session.scalars(
                select(ProfessionalWorkSubjectRow)
                .where(ProfessionalWorkSubjectRow.professional_work_id == work.id)
                .order_by(ProfessionalWorkSubjectRow.position)
            )
        ).all()
    )


async def list_evidence(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> list[ProfessionalWorkEvidenceRow]:
    return list(
        (
            await session.scalars(
                select(ProfessionalWorkEvidenceRow)
                .where(ProfessionalWorkEvidenceRow.professional_work_id == work.id)
                .order_by(ProfessionalWorkEvidenceRow.admitted_at)
            )
        ).all()
    )


async def list_work_exceptions(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    status: str | None = None,
    blocking: bool | None = None,
) -> list[ProfessionalWorkExceptionRow]:
    stmt = select(ProfessionalWorkExceptionRow).where(
        ProfessionalWorkExceptionRow.professional_work_id == work.id,
    )
    if status is not None:
        stmt = stmt.where(ProfessionalWorkExceptionRow.status == status)
    if blocking is not None:
        stmt = stmt.where(ProfessionalWorkExceptionRow.blocking.is_(blocking))
    return list(
        (
            await session.scalars(
                stmt.order_by(
                    ProfessionalWorkExceptionRow.blocking.desc(),
                    ProfessionalWorkExceptionRow.created_at,
                )
            )
        ).all()
    )


async def list_acceptances(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> list[ProfessionalWorkAcceptanceRow]:
    return list(
        (
            await session.scalars(
                select(ProfessionalWorkAcceptanceRow)
                .where(ProfessionalWorkAcceptanceRow.professional_work_id == work.id)
                .order_by(ProfessionalWorkAcceptanceRow.decided_at)
            )
        ).all()
    )


async def list_economics_events(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> list[ProfessionalWorkEconomicsEventRow]:
    return list(
        (
            await session.scalars(
                select(ProfessionalWorkEconomicsEventRow)
                .where(ProfessionalWorkEconomicsEventRow.professional_work_id == work.id)
                .order_by(ProfessionalWorkEconomicsEventRow.occurred_at)
            )
        ).all()
    )


async def record_revision(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
    user_id: str,
    change_summary: str,
    change_type: str,
    supersedes_accepted_version: int | None = None,
) -> ProfessionalWorkRevisionRow:
    subjects = await list_subjects(session, work=work)
    evidence = await list_evidence(session, work=work)
    components = list(
        (
            await session.scalars(
                select(ProfessionalWorkComponentRow)
                .where(
                    ProfessionalWorkComponentRow.professional_work_id == work.id,
                )
                .order_by(ProfessionalWorkComponentRow.created_at)
            )
        ).all()
    )
    outputs = await list_work_outputs(session, work=work)
    snapshot = {
        "assignment_type": work.assignment_type,
        "title": work.title,
        "purpose": work.purpose,
        "instructions": work.instructions,
        "status": work.status,
        "scope": work.scope or {},
        "exclusions": work.exclusions or [],
        "expected_outputs": work.expected_outputs or [],
        "responsibility_manifest": work.responsibility_manifest or {},
        "source_cutoff_at": _iso(work.source_cutoff_at),
        "due_at": _iso(work.due_at),
        "owner_user_id": work.owner_user_id,
        "reviewer_user_id": work.reviewer_user_id,
        "deal_context_id": work.deal_context_id,
        "attention_reason": work.attention_reason,
        "next_action": work.next_action,
        "subjects": [serialize_subject(row) for row in subjects],
        "evidence": [
            {
                **serialize_evidence(row),
                "admitted_at": _iso(row.admitted_at),
                "as_of_date": _iso(row.as_of_date),
                "effective_date": _iso(row.effective_date),
            }
            for row in evidence
        ],
        "components": [
            {
                "component_link_id": item.id,
                "component_type": item.component_type,
                "component_id": (
                    item.work_document_interpretation_run_id
                    or item.document_interpretation_run_id
                    or item.tabular_id
                    or item.analysis_run_id
                    or item.valuation_run_id
                    or item.diligence_issue_id
                    or item.deliverable_id
                    or item.work_output_id
                ),
                "role": item.role,
            }
            for item in components
        ],
        "outputs": [_json_snapshot_value(serialize_work_output(item)) for item in outputs],
        "production_basis": await capture_work_production_basis(session, work=work),
    }
    row = ProfessionalWorkRevisionRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        version=work.version,
        snapshot=snapshot,
        change_type=change_type,
        change_summary=change_summary,
        supersedes_accepted_version=supersedes_accepted_version,
        changed_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def capture_work_production_basis(
    session: AsyncSession,
    *,
    work: ProfessionalWorkRow,
) -> dict[str, Any]:
    """Pin production identities/content separately from mutable review statuses."""
    components = list(
        (
            await session.scalars(
                select(ProfessionalWorkComponentRow)
                .where(
                    ProfessionalWorkComponentRow.professional_work_id == work.id,
                )
                .order_by(ProfessionalWorkComponentRow.id)
            )
        ).all()
    )
    deliverable_ids = [item.deliverable_id for item in components if item.deliverable_id]
    versions = (
        list(
            (
                await session.scalars(
                    select(ProductionDeliverableVersionRow)
                    .where(
                        ProductionDeliverableVersionRow.deliverable_id.in_(deliverable_ids),
                    )
                    .order_by(
                        ProductionDeliverableVersionRow.deliverable_id,
                        ProductionDeliverableVersionRow.version.desc(),
                    )
                )
            ).all()
        )
        if deliverable_ids
        else []
    )
    latest: dict[str, ProductionDeliverableVersionRow] = {}
    for version in versions:
        latest.setdefault(version.deliverable_id, version)
    facts = list(
        (
            await session.scalars(
                select(ProfessionalWorkFactRow)
                .where(
                    ProfessionalWorkFactRow.professional_work_id == work.id,
                    ProfessionalWorkFactRow.is_current.is_(True),
                )
                .order_by(ProfessionalWorkFactRow.id)
            )
        ).all()
    )
    outputs = await list_work_outputs(session, work=work)
    component_content: list[dict[str, Any]] = []
    for field, model, content_fields in (
        ("analysis_run_id", DealUnderwritingRunRow, ("assumptions", "metrics", "source_snapshot", "model_artifact_id")),
        (
            "valuation_run_id",
            DealValuationRunRow,
            ("assumptions", "method_results", "conclusion", "source_snapshot", "input_hash"),
        ),
        (
            "diligence_issue_id",
            DealDiligenceIssueRow,
            ("title", "description", "severity", "impact", "evidence", "resolution"),
        ),
        ("tabular_id", TabularTableRow, ("version", "acceptance_snapshot", "accepted_at")),
    ):
        identifiers = [getattr(item, field) for item in components if getattr(item, field)]
        if not identifiers:
            continue
        component_model: Any = model
        component_rows = (
            await session.scalars(
                select(component_model).where(component_model.id.in_(identifiers)).order_by(component_model.id)
            )
        ).all()
        for component_row in component_rows:
            content: dict[str, Any] = {
                "kind": field,
                "id": component_row.id,
                **{name: getattr(component_row, name) for name in content_fields},
            }
            if field == "tabular_id":
                columns = (
                    await session.scalars(
                        select(TabularColumnRow)
                        .where(
                            TabularColumnRow.tabular_id == component_row.id,
                        )
                        .order_by(TabularColumnRow.id)
                    )
                ).all()
                cells = (
                    await session.scalars(
                        select(TabularCellRow)
                        .where(
                            TabularCellRow.tabular_id == component_row.id,
                        )
                        .order_by(TabularCellRow.id)
                    )
                ).all()
                sources = (
                    (
                        await session.scalars(
                            select(TabularCellSourceRow)
                            .where(
                                TabularCellSourceRow.cell_id.in_([cell.id for cell in cells]),
                            )
                            .order_by(TabularCellSourceRow.id)
                        )
                    ).all()
                    if cells
                    else []
                )
                content["columns"] = [
                    {
                        name: getattr(column, name)
                        for name in (
                            "id",
                            "key",
                            "data_type",
                            "mode",
                            "instruction",
                            "calculation",
                            "dependency_column_ids",
                            "conditions",
                            "format_config",
                        )
                    }
                    for column in columns
                ]
                content["cells"] = [
                    {
                        name: getattr(cell, name)
                        for name in (
                            "id",
                            "row_id",
                            "column_id",
                            "value",
                            "basis",
                            "revision_number",
                            "provenance_sources",
                            "is_stale",
                        )
                    }
                    for cell in cells
                ]
                content["sources"] = [
                    {column.name: getattr(source, column.name) for column in source.__table__.columns}
                    for source in sources
                ]
            component_content.append(content)
    return _json_snapshot_value(
        {
            "component_link_ids": [item.id for item in components],
            "component_content": component_content,
            "current_fact_ids": [item.id for item in facts],
            "facts": [
                {
                    name: getattr(item, name)
                    for name in (
                        "id",
                        "canonical_key",
                        "scope_type",
                        "scope_id",
                        "value",
                        "data_type",
                        "unit",
                        "currency",
                        "effective_date",
                        "valid_to",
                    )
                }
                for item in facts
            ],
            "outputs": [
                {
                    "output_id": item.id,
                    "artifact_id": item.artifact_id,
                    "artifact_version": item.artifact_version,
                    "source_snapshot": item.source_snapshot,
                }
                for item in sorted(outputs, key=lambda item: item.id)
            ],
            "deliverable_versions": [
                {
                    "deliverable_id": item.deliverable_id,
                    "version_id": item.id,
                    "version": item.version,
                    "artifact_id": item.artifact_id,
                    "output_snapshot": item.output_snapshot,
                    "source_snapshot": item.source_snapshot,
                }
                for item in latest.values()
            ],
        }
    )


def serialize_subject(row: ProfessionalWorkSubjectRow) -> dict[str, Any]:
    subject_id = row.deal_id or row.property_id or row.lease_id or row.vault_file_id or row.subject_key
    return {
        "subject_link_id": row.id,
        "subject_type": row.subject_type,
        "subject_id": subject_id,
        "role": row.role,
        "position": row.position,
    }


def serialize_evidence(row: ProfessionalWorkEvidenceRow) -> dict[str, Any]:
    return {
        "evidence_link_id": row.id,
        "vault_file_id": row.vault_file_id,
        "vault_file_version": row.vault_file_version,
        "content_hash": row.content_hash,
        "role": row.role,
        "declared_document_kind": row.declared_document_kind,
        "as_of_date": row.as_of_date,
        "effective_date": row.effective_date,
        "admitted_by_user_id": row.admitted_by_user_id,
        "admitted_at": row.admitted_at,
    }


def serialize_acceptance(row: ProfessionalWorkAcceptanceRow) -> dict[str, Any]:
    return {
        "acceptance_id": row.id,
        "professional_work_id": row.professional_work_id,
        "work_revision_id": row.work_revision_id,
        "work_version": row.work_version,
        "decision": row.decision,
        "note": row.note,
        "unresolved_material_matters": row.unresolved_material_matters or [],
        "responsibility_manifest": row.responsibility_manifest or {},
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewer_role": row.reviewer_role,
        "authority_source": row.authority_source,
        "decided_at": row.decided_at,
    }


def serialize_economics_event(row: ProfessionalWorkEconomicsEventRow) -> dict[str, Any]:
    return {
        "event_id": row.id,
        "event_type": row.event_type,
        "quantity": str(row.quantity) if row.quantity is not None else None,
        "unit": row.unit,
        "amount": str(row.amount) if row.amount is not None else None,
        "currency": row.currency,
        "metadata": row.metadata_ or {},
        "occurred_at": row.occurred_at,
        "recorded_by_user_id": row.recorded_by_user_id,
    }


def serialize_work_exception(row: ProfessionalWorkExceptionRow) -> dict[str, Any]:
    return {
        "exception_id": row.id,
        "professional_work_id": row.professional_work_id,
        "source_exception_id": row.source_exception_id,
        "exception_key": row.exception_key,
        "category": row.category,
        "responsibility": row.responsibility,
        "severity": row.severity,
        "blocking": row.blocking,
        "status": row.status,
        "title": row.title,
        "detail": row.detail,
        "context": row.context or {},
        "assigned_user_id": row.assigned_user_id,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_work_output(row: ProfessionalWorkOutputRow) -> dict[str, Any]:
    return {
        "output_id": row.id,
        "professional_work_id": row.professional_work_id,
        "artifact_id": row.artifact_id,
        "artifact_version": row.artifact_version,
        "title": row.title,
        "format": row.format,
        "status": row.status,
        "source_snapshot": row.source_snapshot or {},
        "production_metadata": row.production_metadata or {},
        "produced_by": row.produced_by,
        "created_by_user_id": row.created_by_user_id,
        "submitted_at": row.submitted_at,
        "created_at": row.created_at,
    }


def _json_snapshot_value(value: Any) -> Any:
    """Make authority snapshots durable on every supported database backend."""

    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_snapshot_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_snapshot_value(item) for item in value]
    return value


def serialize_work_output_acceptance(
    row: ProfessionalWorkOutputAcceptanceRow,
) -> dict[str, Any]:
    return {
        "output_acceptance_id": row.id,
        "professional_work_output_id": row.professional_work_output_id,
        "decision": row.decision,
        "note": row.note,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewer_role": row.reviewer_role,
        "authority_source": row.authority_source,
        "decided_at": row.decided_at,
    }


async def count_workspace_work(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    filters: list[Any],
) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(ProfessionalWorkRow)
            .where(
                ProfessionalWorkRow.tenant_id == tenant_id,
                ProfessionalWorkRow.workspace_id == workspace_id,
                *filters,
            )
        )
        or 0
    )


async def _validate_subjects(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    subjects: list[dict[str, str]],
    deal_context_id: str | None,
) -> list[dict[str, str]]:
    excluded = await excluded_entities_for_user(
        user_id=user_id,
        tenant_id=tenant_id,
        db=session,
    )
    validated: list[dict[str, str]] = []
    for position, item in enumerate(subjects):
        subject_type = str(item.get("subject_type") or "")
        subject_id = str(item.get("subject_id") or "")
        if subject_type not in WORK_SUBJECT_TYPES or not subject_id:
            raise ValueError(
                "Assignment subjects must be typed Deal, Property, lease, document or document-set references",
            )
        if subject_type == "deal":
            await _load_workspace_target(
                session,
                model=DealRow,
                target_id=subject_id,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                label="Deal subject",
            )
        elif subject_type == "property":
            await _load_workspace_target(
                session,
                model=PropertyRow,
                target_id=subject_id,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                label="Property subject",
            )
        elif subject_type == "lease":
            await _load_workspace_target(
                session,
                model=LeaseRow,
                target_id=subject_id,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                label="Lease subject",
            )
        elif subject_type == "document":
            authorized = await authorized_vault_files(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                db=session,
                requested_ids=[subject_id],
                latest_only=False,
            )
            if not authorized:
                raise WorkEvidenceAccessError(
                    "You cannot establish Work over a document you cannot access",
                )
        else:
            if len(subject_id) > 255:
                raise ValueError("A document-set subject identifier is too long")
        if subject_type != "document_set" and (subject_type, subject_id) in excluded:
            raise WorkEvidenceAccessError(
                "You cannot establish Work over a subject hidden by an ethical wall",
            )
        validated.append(
            {
                "subject_type": subject_type,
                "subject_id": subject_id,
                "role": str(item.get("role") or ("primary" if position == 0 else "supporting")),
            }
        )
    if deal_context_id:
        if ("deal", deal_context_id) in excluded:
            raise WorkEvidenceAccessError(
                "You cannot establish Work in a Deal hidden by an ethical wall",
            )
        deal_subject_ids = {item["subject_id"] for item in validated if item["subject_type"] == "deal"}
        if deal_subject_ids and deal_context_id not in deal_subject_ids:
            raise ValueError("deal_context_id must match a Deal subject when one is supplied")
    return validated


async def _validate_evidence(
    session: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    caller_role: str,
    evidence: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], VaultFileRow]]:
    # The canonical Vault resolver derives workspace role itself and then
    # applies every active wall. A caller role must never bypass that policy.
    del caller_role
    requested_ids = [str(item.get("vault_file_id") or "") for item in evidence]
    authorized = await authorized_vault_files(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        db=session,
        requested_ids=requested_ids,
        latest_only=False,
    )
    by_id = {str(row.id): row for row in authorized}
    if set(requested_ids) != set(by_id):
        raise WorkEvidenceAccessError("You cannot admit evidence you cannot access")
    return [(item, by_id[str(item.get("vault_file_id") or "")]) for item in evidence]


async def _load_workspace_target(
    session: AsyncSession,
    *,
    model: Any,
    target_id: str,
    tenant_id: str,
    workspace_id: str,
    label: str,
) -> Any:
    target = await session.get(model, target_id)
    if (
        target is None
        or getattr(target, "tenant_id", None) != tenant_id
        or getattr(target, "workspace_id", None) != workspace_id
    ):
        raise WorkAuthorityNotFoundError(f"{label} not found in this workspace")
    return target


def _normalize_unique_references(
    values: list[dict[str, str]],
    *,
    key: str,
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in values:
        value = str(item.get(key) or "").strip()
        type_value = str(item.get("subject_type") or "") if key == "subject_id" else ""
        unique_key = (type_value, value)
        if not value:
            raise ValueError(f"{key} is required")
        if unique_key in seen:
            raise ValueError("Professional Work references must be unique")
        seen.add(unique_key)
        normalized.append(dict(item))
    return normalized


def _normalize_external_references(
    values: list[dict[str, str | None]],
) -> list[dict[str, str | None]]:
    normalized: list[dict[str, str | None]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in values:
        source_system = str(item.get("source_system") or "").strip().lower()
        object_type = str(item.get("object_type") or "").strip().lower()
        external_id = str(item.get("external_id") or "").strip()
        if not source_system or not object_type or not external_id:
            raise ValueError(
                "External references require source_system, object_type and external_id",
            )
        key = (source_system, object_type, external_id)
        if key in seen:
            raise ValueError("Professional Work external references must be unique")
        seen.add(key)
        normalized.append(
            {
                "source_system": source_system,
                "object_type": object_type,
                "external_id": external_id,
                "source_url": item.get("source_url"),
            }
        )
    return normalized


def _assert_expected_version(work: ProfessionalWorkRow, expected_version: int) -> None:
    if work.version != expected_version:
        raise WorkAuthorityConflictError(
            f"Professional Work changed from version {expected_version} to {work.version}",
        )


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


__all__ = [
    "WORK_AUTHORITY_STATUSES",
    "WORK_ECONOMICS_EVENT_TYPES",
    "WORK_EXCEPTION_RESPONSIBILITIES",
    "WORK_SUBJECT_TYPES",
    "WorkAuthorityConflictError",
    "WorkAuthorityNotFoundError",
    "WorkEvidenceAccessError",
    "assert_evidence_entitlement",
    "assert_subject_entitlement",
    "admit_evidence",
    "begin_correction",
    "count_workspace_work",
    "create_work",
    "create_work_output",
    "decide_work_output",
    "decide_work_acceptance",
    "get_authorized_work",
    "list_acceptances",
    "list_economics_events",
    "list_evidence",
    "list_work_outputs",
    "list_work_exceptions",
    "list_subjects",
    "record_economics_event",
    "resolve_work_exception",
    "serialize_acceptance",
    "serialize_economics_event",
    "serialize_evidence",
    "serialize_work_exception",
    "serialize_work_output",
    "serialize_work_output_acceptance",
    "serialize_subject",
    "submit_work",
    "submit_work_output",
    "update_work",
    "upsert_work_exception",
    "validate_responsibility_manifest",
    "work_completion_standard",
    "work_submission_readiness",
]
