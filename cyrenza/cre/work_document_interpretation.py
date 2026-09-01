"""Work-owned CRE document interpretation.

Vault owns the immutable source and parser-independent structure. Professional
Work owns the bounded interpretation, candidate review, admitted facts,
document authority and exceptions. A Deal is optional context, never a hidden
prerequisite.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import and_, or_, select, update

from cyrenza.cre.document_classification import (
    classification_requires_confirmation,
    classify_cre_document,
)
from cyrenza.cre.document_interpretation import (
    _PROFESSIONAL_JUDGMENT_FINDINGS,
    _apply_cross_candidate_checks,
    _bind_candidate_scopes,
    _candidate_exception_route,
    _candidate_findings,
    _candidate_period_bounds,
    _date_ranges_overlap,
    _deduplicate_candidates,
    _extract_deterministic_candidates,
    _extract_model_candidates,
    _parse_model_candidates,
    _values_equal,
)
from cyrenza.cre.document_structure import create_or_replace_structure
from cyrenza.cre.evidence_contracts import EvidenceContract, evidence_contract
from cyrenza.cre.work_authority import (
    WorkAuthorityConflictError,
    resolve_work_exception,
    upsert_work_exception,
)
from cyrenza.db_typing import affected_rows
from cyrenza.models import (
    ProfessionalWorkCandidateFactRow,
    ProfessionalWorkCandidateFactSourceRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkDocumentInterpretationRunRow,
    ProfessionalWorkDocumentRelationshipRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkFactRow,
    ProfessionalWorkFactSourceRow,
    ProfessionalWorkRow,
    VaultFileRow,
)

logger = structlog.get_logger(__name__)

_ACTIVE_STATUSES = frozenset({"queued", "processing", "retrying"})
_BACKOFF_BASE_SECONDS = 60
_BACKOFF_MAX_SECONDS = 3600
_RELATIONSHIP_KINDS: dict[str, tuple[set[str], str]] = {
    "lease_amendment": ({"lease", "lease_amendment"}, "amends"),
    "modification_proposal": (
        {"loan_agreement", "modification_proposal"},
        "amends",
    ),
    "construction_budget": ({"construction_budget"}, "supersedes"),
    "operating_statement": ({"operating_statement"}, "restates"),
    "rent_roll": ({"rent_roll"}, "restates"),
    "appraisal": ({"appraisal"}, "supersedes"),
}


@dataclass(frozen=True)
class WorkInterpretationResult:
    run_id: str
    status: str
    outcome: str
    candidate_count: int
    admitted_count: int
    exception_count: int
    predicted_document_kind: str | None
    classification_requires_confirmation: bool
    error: str | None = None


async def enqueue_work_evidence_interpretation(
    session,
    *,
    work: ProfessionalWorkRow,
    evidence: ProfessionalWorkEvidenceRow,
    declared_document_kind: str | None = None,
    force: bool = False,
) -> ProfessionalWorkDocumentInterpretationRunRow:
    """Persist one idempotent Work-evidence interpretation job."""

    await _lock_mutable_work(session, work=work)
    _assert_work_evidence(work, evidence)
    kind = str(declared_document_kind or evidence.declared_document_kind or "other")
    if not force:
        existing = await session.scalar(
            select(ProfessionalWorkDocumentInterpretationRunRow)
            .where(
                ProfessionalWorkDocumentInterpretationRunRow.work_evidence_id
                == evidence.id,
                ProfessionalWorkDocumentInterpretationRunRow.status.in_(
                    _ACTIVE_STATUSES,
                ),
            )
            .order_by(
                ProfessionalWorkDocumentInterpretationRunRow.created_at.desc(),
            )
            .limit(1)
        )
        if existing is not None:
            return existing
    evidence.declared_document_kind = kind
    run = ProfessionalWorkDocumentInterpretationRunRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        work_evidence_id=evidence.id,
        status="queued",
        declared_document_kind=kind,
    )
    session.add(run)
    await session.flush()
    session.add(ProfessionalWorkComponentRow(
        tenant_id=work.tenant_id,
        workspace_id=work.workspace_id,
        professional_work_id=work.id,
        component_type="document_interpretation",
        work_document_interpretation_run_id=run.id,
        role=evidence.role,
        created_by_user_id=evidence.admitted_by_user_id,
    ))
    await session.flush()
    return run


def schedule_work_evidence_interpretation(run_id: str) -> None:
    """Schedule a committed run while retaining database recovery."""

    from cyrenza.observability.task_manager import spawn

    spawn(
        f"work_document_interpretation:{run_id}",
        process_work_evidence_interpretation(run_id),
    )


async def process_work_evidence_interpretation(
    run_id: str,
    *,
    session_factory=None,
) -> None:
    """Claim and execute one durable Work-evidence run."""

    if session_factory is None:
        from cyrenza.db import get_worker_session_factory

        session_factory = get_worker_session_factory()
    now = datetime.now(UTC)
    async with session_factory() as session:
        claim = await session.execute(
            update(ProfessionalWorkDocumentInterpretationRunRow)
            .where(
                ProfessionalWorkDocumentInterpretationRunRow.id == run_id,
                ProfessionalWorkDocumentInterpretationRunRow.status.in_(
                    {"queued", "retrying"},
                ),
                ProfessionalWorkDocumentInterpretationRunRow.attempts
                < ProfessionalWorkDocumentInterpretationRunRow.max_attempts,
            )
            .values(
                status="processing",
                attempts=(
                    ProfessionalWorkDocumentInterpretationRunRow.attempts + 1
                ),
                next_retry_at=None,
                started_at=now,
                completed_at=None,
                error=None,
            )
        )
        if affected_rows(claim) != 1:
            await session.rollback()
            return
        await session.commit()
        run = await session.get(ProfessionalWorkDocumentInterpretationRunRow, run_id)
        if run is None:
            return

    try:
        async with session_factory() as session:
            run = await session.get(
                ProfessionalWorkDocumentInterpretationRunRow,
                run_id,
            )
            if run is None:
                return
            work = await session.get(ProfessionalWorkRow, run.professional_work_id)
            evidence = await session.get(
                ProfessionalWorkEvidenceRow,
                run.work_evidence_id,
            )
            if work is None or evidence is None:
                raise RuntimeError("Professional Work evidence no longer exists")
            await interpret_work_evidence(
                session,
                work=work,
                evidence=evidence,
                run=run,
            )
            await session.commit()
    # rationale: this durable worker boundary must record any parser/provider or
    # database failure for retry rather than leave a claimed run processing forever.
    except Exception as exc:
        logger.exception(
            "work_document_interpretation_failed",
            run_id=run_id,
            error=str(exc),
        )
        await _record_attempt_failure(
            run_id,
            error=str(exc),
            session_factory=session_factory,
        )


async def interpret_work_evidence(
    session,
    *,
    work: ProfessionalWorkRow,
    evidence: ProfessionalWorkEvidenceRow,
    run: ProfessionalWorkDocumentInterpretationRunRow | None = None,
    declared_document_kind: str | None = None,
    extraction: dict[str, Any] | None = None,
    model_candidates: list[dict[str, Any]] | None = None,
    allow_model: bool = True,
) -> WorkInterpretationResult:
    """Interpret exact Work evidence without requiring a Deal."""

    await _lock_mutable_work(session, work=work)
    _assert_work_evidence(work, evidence)
    file_row = await session.get(VaultFileRow, evidence.vault_file_id)
    if (
        file_row is None
        or file_row.tenant_id != work.tenant_id
        or file_row.workspace_id != work.workspace_id
        or int(file_row.version or 1) != evidence.vault_file_version
        or file_row.status != "ready"
        or file_row.security_status != "clean"
        or file_row.deleted_at is not None
    ):
        raise ValueError(
            "Professional Work evidence is not the admitted ready Vault version",
        )
    if evidence.content_hash and file_row.content_hash != evidence.content_hash:
        raise ValueError("Professional Work evidence content hash changed")

    kind = str(
        declared_document_kind
        or (run.declared_document_kind if run else None)
        or evidence.declared_document_kind
        or "other"
    )
    evidence.declared_document_kind = kind
    if run is None:
        run = await enqueue_work_evidence_interpretation(
            session,
            work=work,
            evidence=evidence,
            declared_document_kind=kind,
        )
    run.status = "processing"
    run.declared_document_kind = kind
    if run.attempts == 0:
        run.attempts = 1
    run.started_at = run.started_at or datetime.now(UTC)

    structure, canonical = await create_or_replace_structure(
        session,
        file_row=file_row,
        extraction=extraction,
    )
    run.structure_id = structure.id
    predictions = classify_cre_document(
        filename=file_row.filename,
        text=canonical.text,
    )
    top = predictions[0] if predictions else None
    requires_confirmation = classification_requires_confirmation(
        predictions,
        declared_document_kind=kind,
    )
    run.predicted_document_kind = top.document_kind if top else None
    run.classification_confidence = top.confidence if top else None
    run.classification_candidates = [item.to_dict() for item in predictions]
    run.classification_requires_confirmation = requires_confirmation
    selected_kind = top.document_kind if kind == "other" and top else kind
    contract = evidence_contract(selected_kind)
    run.evidence_contract_kind = contract.document_kind
    run.evidence_contract_version = contract.version
    generated: dict[str, dict[str, Any]] = {}

    if canonical.status in {"unsupported", "unreadable"}:
        generated[f"interpretation:{canonical.status}"] = {
            "category": canonical.status,
            "responsibility": "system_production",
            "severity": "high",
            "blocking": True,
            "title": (
                "Unsupported document format"
                if canonical.status == "unsupported"
                else "Document is unreadable"
            ),
            "detail": canonical.error or "No reliable content was recovered.",
            "context": canonical.metrics,
        }
        return await _complete_run(
            session,
            work=work,
            evidence=evidence,
            run=run,
            outcome=canonical.status,
            candidates=[],
            admitted_count=0,
            generated=generated,
            metrics={"structure": canonical.metrics},
        )

    if requires_confirmation and (kind == "other" or (top and top.document_kind != kind)):
        generated["interpretation:classification"] = {
            "category": "classification_required",
            "responsibility": "client_evidence",
            "severity": "high",
            "blocking": True,
            "title": "Document classification requires confirmation",
            "detail": (
                f"Declared as {kind}; Cyrenza predicts "
                f"{top.document_kind if top else 'unknown'}."
            ),
            "context": {"predictions": run.classification_candidates},
        }
        return await _complete_run(
            session,
            work=work,
            evidence=evidence,
            run=run,
            outcome="classification_required",
            candidates=[],
            admitted_count=0,
            generated=generated,
            metrics={"structure": canonical.metrics},
        )

    inputs = _extract_deterministic_candidates(canonical, contract)
    model_metrics: dict[str, Any] = {
        "attempted": False,
        "batch_count": 0,
        "completed_batch_count": 0,
        "failed_batch_count": 0,
    }
    if model_candidates is not None:
        inputs.extend(
            _parse_model_candidates(
                model_candidates,
                canonical=canonical,
                contract=contract,
            )
        )
        model_metrics.update({
            "attempted": True,
            "provided_by_caller": True,
            "batch_count": 1,
            "completed_batch_count": 1,
        })
    elif allow_model and contract.extraction_mode in {"long_form", "mixed", "layout"}:
        model_inputs, model_metrics = await _extract_model_candidates(
            canonical,
            contract,
        )
        inputs.extend(model_inputs)
    _bind_candidate_scopes(inputs, contract)
    inputs = _deduplicate_candidates(inputs)
    persisted = await _persist_candidates(
        session,
        work=work,
        evidence=evidence,
        run=run,
        canonical=canonical,
        contract=contract,
        candidates=inputs,
    )
    _apply_cross_candidate_checks(persisted)
    relationship, ambiguous, alternatives = await _infer_relationship(
        session,
        work=work,
        evidence=evidence,
        contract=contract,
        candidates=[row for row, _sources, _spec in persisted],
    )
    admitted_count = 0
    for candidate, sources, spec in persisted:
        if candidate.validation_status != "passed":
            continue
        admitted_count += int(await _admit_candidate(
            session,
            work=work,
            evidence=evidence,
            candidate=candidate,
            sources=sources,
            spec=spec,
        ))

    observed = {row.canonical_key for row, _sources, _spec in persisted}
    missing = sorted(contract.required_keys - observed)
    if missing:
        generated["interpretation:required_coverage"] = {
            "category": "required_evidence_missing",
            "responsibility": "system_production",
            "severity": "high",
            "blocking": True,
            "title": "Required document evidence was not recovered",
            "detail": "Missing required evidence: " + ", ".join(missing),
            "context": {"missing_keys": missing},
        }
    review = [
        row for row, _sources, _spec in persisted
        if row.validation_status == "requires_review"
    ]
    if review:
        generated["interpretation:candidate_review"] = {
            "category": "candidate_review",
            "responsibility": _candidate_exception_route(review),
            "severity": "medium",
            "blocking": True,
            "title": f"{len(review)} extracted fact(s) require review",
            "detail": "Material ambiguity or conflicting evidence prevents admission.",
            "context": {
                "candidate_ids": [row.id for row in review[:100]],
                "keys": sorted({row.canonical_key for row in review}),
            },
        }
    if canonical.status == "partial":
        generated["interpretation:partial_source"] = {
            "category": "partial_source",
            "responsibility": "system_production",
            "severity": "high",
            "blocking": True,
            "title": "Document extraction is incomplete",
            "detail": "One or more pages or structural nodes were not recovered.",
            "context": canonical.metrics,
        }
    if model_metrics.get("failed_batch_count"):
        generated["interpretation:model_extraction_coverage"] = {
            "category": "model_extraction_incomplete",
            "responsibility": "system_production",
            "severity": "high",
            "blocking": True,
            "title": "Semantic document extraction is incomplete",
            "detail": "One or more semantic extraction batches failed.",
            "context": model_metrics,
        }
    if not persisted:
        generated["interpretation:no_material_evidence"] = {
            "category": "no_material_evidence",
            "responsibility": "system_production",
            "severity": "medium",
            "blocking": True,
            "title": "No contract evidence was extracted",
            "detail": "The source produced no contract-conforming candidates.",
            "context": {"contract_kind": contract.document_kind},
        }
    if ambiguous:
        generated["interpretation:relationship_ambiguity"] = {
            "category": "document_relationship_ambiguous",
            "responsibility": "professional_judgment",
            "severity": "high",
            "blocking": True,
            "title": "Controlling document relationship is ambiguous",
            "detail": "Cyrenza will not choose a controlling document without authority.",
            "context": {"alternatives": alternatives},
        }
    outcome = "interpreted_with_exceptions" if generated else "interpreted"
    coverage = (
        len(contract.required_keys & observed) / len(contract.required_keys)
        if contract.required_keys else 1.0
    )
    return await _complete_run(
        session,
        work=work,
        evidence=evidence,
        run=run,
        outcome=outcome,
        candidates=[row for row, _source, _spec in persisted],
        admitted_count=admitted_count,
        generated=generated,
        metrics={
            "structure": canonical.metrics,
            "candidate_count": len(persisted),
            "admitted_count": admitted_count,
            "review_candidate_count": len(review),
            "required_field_coverage": round(coverage, 6),
            "missing_required_keys": missing,
            "model_extraction": model_metrics,
            "document_relationship": {
                "relationship_id": relationship.id if relationship else None,
                "ambiguous": ambiguous,
                "alternatives": alternatives,
            },
        },
    )


async def review_work_candidate(
    session,
    *,
    work: ProfessionalWorkRow,
    candidate: ProfessionalWorkCandidateFactRow,
    decision: str,
    user_id: str,
) -> ProfessionalWorkCandidateFactRow:
    """Apply authorized review without allowing a system failure override."""

    await _lock_mutable_work(session, work=work)
    if candidate.professional_work_id != work.id:
        raise ValueError("Professional Work candidate not found")
    if decision not in {"approved", "rejected"}:
        raise ValueError("Candidate decision must be approved or rejected")
    if decision == "rejected":
        candidate.admission_status = "rejected"
        candidate.reviewed_by_user_id = user_id
        candidate.reviewed_at = datetime.now(UTC)
        await session.flush()
        return candidate
    unresolved = [
        finding for finding in candidate.validation_findings or []
        if finding.get("code") not in _PROFESSIONAL_JUDGMENT_FINDINGS
    ]
    if unresolved:
        raise ValueError(
            "Candidate has unresolved system-production failures; approval cannot override them",
        )
    sources = list((await session.scalars(
        select(ProfessionalWorkCandidateFactSourceRow).where(
            ProfessionalWorkCandidateFactSourceRow.candidate_fact_id == candidate.id,
        )
    )).all())
    run = await session.get(
        ProfessionalWorkDocumentInterpretationRunRow,
        candidate.interpretation_run_id,
    )
    evidence = await session.get(
        ProfessionalWorkEvidenceRow,
        candidate.work_evidence_id,
    )
    if not sources or run is None or evidence is None or not run.evidence_contract_kind:
        raise ValueError("Candidate interpretation evidence is unavailable")
    spec = evidence_contract(run.evidence_contract_kind).field(candidate.canonical_key)
    if spec is None:
        raise ValueError("Candidate is outside the evidence contract")
    admitted = await _admit_candidate(
        session,
        work=work,
        evidence=evidence,
        candidate=candidate,
        sources=sources,
        spec=spec,
        human_approved=True,
    )
    if not admitted:
        raise ValueError(
            "Candidate still requires a confirmed controlling-document relationship",
        )
    candidate.validation_status = "passed"
    candidate.validation_findings = []
    candidate.reviewed_by_user_id = user_id
    candidate.reviewed_at = datetime.now(UTC)
    remaining = await session.scalar(
        select(ProfessionalWorkCandidateFactRow.id).where(
            ProfessionalWorkCandidateFactRow.interpretation_run_id == run.id,
            ProfessionalWorkCandidateFactRow.id != candidate.id,
            ProfessionalWorkCandidateFactRow.admission_status == "needs_review",
        )
    )
    if remaining is None:
        exception = await _work_exception(
            session,
            work_id=work.id,
            evidence_id=evidence.id,
            suffix="interpretation:candidate_review",
        )
        if exception is not None and exception.status == "open":
            await resolve_work_exception(
                session,
                work=work,
                exception=exception,
                user_id=user_id,
                decision="resolved",
                resolution="All document candidates were reviewed.",
                system_resolution=(exception.responsibility == "system_production"),
            )
    await session.flush()
    return candidate


async def decide_work_document_relationship(
    session,
    *,
    work: ProfessionalWorkRow,
    relationship: ProfessionalWorkDocumentRelationshipRow,
    decision: str,
    user_id: str,
) -> ProfessionalWorkDocumentRelationshipRow:
    await _lock_mutable_work(session, work=work)
    if relationship.professional_work_id != work.id:
        raise ValueError("Professional Work document relationship not found")
    if decision not in {"confirmed", "rejected"}:
        raise ValueError("Relationship decision must be confirmed or rejected")
    relationship.status = decision
    relationship.confirmed_by_user_id = user_id
    relationship.confirmed_at = datetime.now(UTC)
    await session.flush()
    return relationship


async def list_work_facts(session, *, work: ProfessionalWorkRow) -> list[dict[str, Any]]:
    rows = list((await session.scalars(
        select(ProfessionalWorkFactRow)
        .where(ProfessionalWorkFactRow.professional_work_id == work.id)
        .order_by(
            ProfessionalWorkFactRow.scope_type,
            ProfessionalWorkFactRow.scope_id,
            ProfessionalWorkFactRow.canonical_key,
            ProfessionalWorkFactRow.created_at,
        )
    )).all())
    result: list[dict[str, Any]] = []
    for row in rows:
        sources = list((await session.scalars(
            select(ProfessionalWorkFactSourceRow).where(
                ProfessionalWorkFactSourceRow.professional_work_fact_id == row.id,
            )
        )).all())
        result.append(serialize_work_fact(row, sources=sources))
    return result


def serialize_work_fact(
    row: ProfessionalWorkFactRow,
    *,
    sources: list[ProfessionalWorkFactSourceRow],
) -> dict[str, Any]:
    return {
        "fact_id": row.id,
        "canonical_key": row.canonical_key,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "value": row.value,
        "display_value": row.display_value,
        "data_type": row.data_type,
        "unit": row.unit,
        "currency": row.currency,
        "extraction_method": row.extraction_method,
        "review_status": row.review_status,
        "effective_date": row.effective_date,
        "valid_to": row.valid_to,
        "supersedes_fact_id": row.supersedes_fact_id,
        "is_current": row.is_current,
        "sources": [{
            "work_evidence_id": source.work_evidence_id,
            "vault_file_id": source.vault_file_id,
            "vault_file_version": source.vault_file_version,
            "source_locator": source.source_locator or {},
            "quoted_text": source.quoted_text,
            "source_hash": source.source_hash,
        } for source in sources],
    }


async def _persist_candidates(
    session,
    *,
    work,
    evidence,
    run,
    canonical,
    contract,
    candidates,
):
    by_id = canonical.by_id
    persisted = []
    for item in candidates:
        spec = contract.field(item.canonical_key)
        node = by_id.get(item.source_node_id)
        if spec is None or node is None:
            continue
        candidate = ProfessionalWorkCandidateFactRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_id=work.id,
            work_evidence_id=evidence.id,
            interpretation_run_id=run.id,
            canonical_key=item.canonical_key,
            scope_type=item.scope_type,
            scope_id=item.scope_id,
            value=item.value,
            display_value=item.display_value,
            data_type=item.data_type,
            unit=item.unit,
            currency=item.currency,
            effective_date=item.effective_date or evidence.effective_date,
            period=item.period,
            definition=item.definition,
            extraction_method=item.extraction_method,
            confidence=item.confidence,
            alternatives=item.alternatives,
        )
        findings = _candidate_findings(item, node=node, spec=spec)
        if canonical.status != "complete":
            findings.append({
                "code": "document_quality_requires_review",
                "severity": "blocking",
                "detail": "Incomplete document recovery prevents authoritative admission.",
            })
        current = await _current_fact(session, work=work, candidate=candidate)
        if current is not None and not _values_equal(current.value, item.value):
            findings.append({
                "code": "authoritative_value_conflict",
                "severity": "blocking",
                "detail": "Candidate conflicts with current authoritative Work evidence.",
                "current_fact_id": current.id,
            })
        if spec.requires_professional_review:
            findings.append({
                "code": "professional_interpretation_required",
                "severity": "blocking",
                "detail": "The evidence contract reserves this term for professional review.",
            })
        candidate.validation_findings = findings
        candidate.validation_status = "requires_review" if findings else "passed"
        candidate.admission_status = "needs_review" if findings else "candidate"
        session.add(candidate)
        await session.flush()
        sources: list[ProfessionalWorkCandidateFactSourceRow] = []
        references = [
            (item.source_node_id, item.quoted_text),
            *list(item.additional_sources),
        ]
        seen_references: set[tuple[str, str]] = set()
        for source_node_id, quoted_text in references:
            if (source_node_id, quoted_text) in seen_references:
                continue
            seen_references.add((source_node_id, quoted_text))
            source_node = by_id.get(source_node_id)
            if source_node is None:
                candidate.validation_status = "requires_review"
                candidate.admission_status = "needs_review"
                candidate.validation_findings = [
                    *list(candidate.validation_findings or []),
                    {
                        "code": "supporting_source_not_resolved",
                        "severity": "blocking",
                        "detail": "A supporting source node is unavailable.",
                    },
                ]
                continue
            normalized_node = " ".join(str(source_node.get("text") or "").split())
            normalized_quote = " ".join(str(quoted_text or "").split())
            if not normalized_quote or normalized_quote not in normalized_node:
                candidate.validation_status = "requires_review"
                candidate.admission_status = "needs_review"
                candidate.validation_findings = [
                    *list(candidate.validation_findings or []),
                    {
                        "code": "supporting_source_quote_not_resolved",
                        "severity": "blocking",
                        "detail": "Supporting evidence does not resolve inside its cited node.",
                    },
                ]
                continue
            source = ProfessionalWorkCandidateFactSourceRow(
                tenant_id=work.tenant_id,
                workspace_id=work.workspace_id,
                candidate_fact_id=candidate.id,
                work_evidence_id=evidence.id,
                canonical_node_id=source_node_id,
                source_locator=dict(source_node.get("locator") or {}),
                quoted_text=quoted_text,
                source_hash=str(source_node.get("source_hash") or ""),
            )
            session.add(source)
            sources.append(source)
        persisted.append((candidate, sources, spec))
    await session.flush()
    return persisted


async def _admit_candidate(
    session,
    *,
    work,
    evidence,
    candidate,
    sources,
    spec,
    human_approved: bool = False,
) -> bool:
    if not sources:
        return False
    if spec.requires_professional_review and not human_approved:
        return False
    period_start, period_end = _candidate_period_bounds(candidate)
    if period_start is not None or period_end is not None:
        rows = list((await session.scalars(
            select(ProfessionalWorkFactRow).where(
                ProfessionalWorkFactRow.professional_work_id == work.id,
                ProfessionalWorkFactRow.canonical_key == candidate.canonical_key,
                ProfessionalWorkFactRow.scope_type == candidate.scope_type,
                ProfessionalWorkFactRow.scope_id == candidate.scope_id,
            )
        )).all())
        overlapping = [
            row for row in rows
            if _date_ranges_overlap(
                period_start,
                period_end,
                row.effective_date,
                row.valid_to,
            )
        ]
        fact = next(
            (
                row for row in overlapping
                if row.effective_date == period_start
                and row.valid_to == period_end
                and _values_equal(row.value, candidate.value)
            ),
            None,
        )
        if fact is None and overlapping:
            return False
        if fact is None:
            today = datetime.now(UTC).date()
            fact = ProfessionalWorkFactRow(
                tenant_id=work.tenant_id,
                workspace_id=work.workspace_id,
                professional_work_id=work.id,
                canonical_key=candidate.canonical_key,
                scope_type=candidate.scope_type,
                scope_id=candidate.scope_id,
                value=candidate.value,
                display_value=candidate.display_value,
                data_type=candidate.data_type,
                unit=candidate.unit,
                currency=candidate.currency,
                extraction_method=candidate.extraction_method,
                review_status="approved" if human_approved else "system_validated",
                effective_date=period_start,
                valid_to=period_end,
                is_current=(
                    (period_start is None or period_start <= today)
                    and (period_end is None or today <= period_end)
                ),
            )
            session.add(fact)
            await session.flush()
        await _attach_work_fact_sources(
            session,
            work=work,
            evidence=evidence,
            fact=fact,
            sources=sources,
        )
        candidate.admission_status = "admitted"
        candidate.admitted_fact_id = fact.id
        await session.flush()
        return True
    current = await _current_fact(session, work=work, candidate=candidate)
    supersedes_id = None
    if current is not None and not _values_equal(current.value, candidate.value):
        if not human_approved:
            return False
        relationship = await session.scalar(
            select(ProfessionalWorkDocumentRelationshipRow).where(
                ProfessionalWorkDocumentRelationshipRow.professional_work_id == work.id,
                ProfessionalWorkDocumentRelationshipRow.from_work_evidence_id == evidence.id,
                ProfessionalWorkDocumentRelationshipRow.relationship_type.in_(
                    {"amends", "supersedes", "restates"},
                ),
                ProfessionalWorkDocumentRelationshipRow.status == "confirmed",
                ProfessionalWorkDocumentRelationshipRow.confirmed_at.is_not(None),
                ProfessionalWorkDocumentRelationshipRow.effective_date.is_not(None),
            )
        )
        if relationship is None:
            return False
        effective_date = candidate.effective_date or relationship.effective_date
        if effective_date is None:
            return False
        if current.effective_date and effective_date < current.effective_date:
            return False
        candidate.effective_date = effective_date
        current.valid_to = effective_date
        current.is_current = effective_date > datetime.now(UTC).date()
        supersedes_id = current.id
        current = None
    if current is None:
        fact = ProfessionalWorkFactRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_id=work.id,
            canonical_key=candidate.canonical_key,
            scope_type=candidate.scope_type,
            scope_id=candidate.scope_id,
            value=candidate.value,
            display_value=candidate.display_value,
            data_type=candidate.data_type,
            unit=candidate.unit,
            currency=candidate.currency,
            extraction_method=candidate.extraction_method,
            review_status="approved" if human_approved else "system_validated",
            effective_date=candidate.effective_date,
            supersedes_fact_id=supersedes_id,
            is_current=(
                candidate.effective_date is None
                or candidate.effective_date <= datetime.now(UTC).date()
            ),
        )
        session.add(fact)
        await session.flush()
    else:
        fact = current
    await _attach_work_fact_sources(
        session,
        work=work,
        evidence=evidence,
        fact=fact,
        sources=sources,
    )
    candidate.admission_status = "admitted"
    candidate.admitted_fact_id = fact.id
    await session.flush()
    return True


async def _attach_work_fact_sources(
    session,
    *,
    work,
    evidence,
    fact,
    sources,
) -> None:
    for source in sources:
        existing = await session.scalar(
            select(ProfessionalWorkFactSourceRow.id).where(
                ProfessionalWorkFactSourceRow.professional_work_fact_id == fact.id,
                ProfessionalWorkFactSourceRow.work_evidence_id == evidence.id,
                ProfessionalWorkFactSourceRow.source_hash == source.source_hash,
            )
        )
        if existing is not None:
            continue
        session.add(ProfessionalWorkFactSourceRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_fact_id=fact.id,
            work_evidence_id=evidence.id,
            vault_file_id=evidence.vault_file_id,
            vault_file_version=evidence.vault_file_version,
            source_locator=source.source_locator or {},
            quoted_text=source.quoted_text,
            source_hash=source.source_hash,
        ))


async def _infer_relationship(
    session,
    *,
    work,
    evidence,
    contract: EvidenceContract,
    candidates,
):
    target = _RELATIONSHIP_KINDS.get(contract.document_kind)
    if target is None:
        return None, False, []
    target_kinds, relationship_type = target
    prior_evidence = list((await session.scalars(
        select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work.id,
            ProfessionalWorkEvidenceRow.id != evidence.id,
            ProfessionalWorkEvidenceRow.declared_document_kind.in_(target_kinds),
        ).order_by(ProfessionalWorkEvidenceRow.admitted_at.desc())
    )).all())
    if not prior_evidence:
        return None, False, []
    candidates_by_evidence: dict[str, list[ProfessionalWorkCandidateFactRow]] = {}
    for prior in prior_evidence:
        rows = list((await session.scalars(
            select(ProfessionalWorkCandidateFactRow).where(
                ProfessionalWorkCandidateFactRow.work_evidence_id == prior.id,
            )
        )).all())
        candidates_by_evidence[prior.id] = rows
    subject_keys = {
        "lease.tenant_name", "lease.suite", "lease.premises",
        "loan.borrower_name", "loan.lender_name", "property.name",
    }
    incoming = _subject_signature(candidates, subject_keys)
    ranked: list[tuple[int, ProfessionalWorkEvidenceRow]] = []
    for prior in prior_evidence:
        prior_signature = _subject_signature(
            candidates_by_evidence.get(prior.id, []),
            subject_keys,
        )
        score = len(incoming & prior_signature) if incoming and prior_signature else 0
        ranked.append((score, prior))
    ranked.sort(key=lambda item: (item[0], item[1].admitted_at), reverse=True)
    positive = [item for item in ranked if item[0] > 0]
    selected = positive[0][1] if len(positive) == 1 else None
    if selected is None and len(prior_evidence) == 1:
        selected = prior_evidence[0]
    if selected is None:
        return None, True, [
            {"work_evidence_id": item.id, "match_score": score}
            for score, item in ranked[:10]
        ]
    row = await session.scalar(
        select(ProfessionalWorkDocumentRelationshipRow).where(
            ProfessionalWorkDocumentRelationshipRow.from_work_evidence_id == evidence.id,
            ProfessionalWorkDocumentRelationshipRow.to_work_evidence_id == selected.id,
            ProfessionalWorkDocumentRelationshipRow.relationship_type == relationship_type,
        )
    )
    if row is None:
        row = ProfessionalWorkDocumentRelationshipRow(
            tenant_id=work.tenant_id,
            workspace_id=work.workspace_id,
            professional_work_id=work.id,
            from_work_evidence_id=evidence.id,
            to_work_evidence_id=selected.id,
            relationship_type=relationship_type,
            status="proposed",
            effective_date=evidence.effective_date,
            confidence=1.0 if len(prior_evidence) == 1 else 0.9,
            evidence=[{"basis": "work_subject_identity"}],
            rationale="Matched within the bounded Work evidence set.",
        )
        session.add(row)
        await session.flush()
    return row, False, []


def _subject_signature(candidates, keys: set[str]) -> set[tuple[str, str]]:
    return {
        (row.canonical_key, str(row.value).strip().casefold())
        for row in candidates
        if row.canonical_key in keys and str(row.value).strip()
    }


async def _current_fact(session, *, work, candidate):
    rows = list((await session.scalars(
        select(ProfessionalWorkFactRow)
        .where(
            ProfessionalWorkFactRow.professional_work_id == work.id,
            ProfessionalWorkFactRow.canonical_key == candidate.canonical_key,
            ProfessionalWorkFactRow.scope_type == candidate.scope_type,
            ProfessionalWorkFactRow.scope_id == candidate.scope_id,
        )
        .order_by(ProfessionalWorkFactRow.created_at.desc())
    )).all())
    start, end = _candidate_period_bounds(candidate)
    if start is None and end is None:
        return next((row for row in rows if row.is_current), None)
    return next(
        (
            row for row in rows
            if _date_ranges_overlap(start, end, row.effective_date, row.valid_to)
        ),
        None,
    )


async def _complete_run(
    session,
    *,
    work,
    evidence,
    run,
    outcome,
    candidates,
    admitted_count,
    generated,
    metrics,
):
    run.status = "completed"
    run.outcome = outcome
    run.metrics = metrics
    run.error = None
    run.next_retry_at = None
    run.completed_at = datetime.now(UTC)
    await _sync_work_exceptions(
        session,
        work=work,
        evidence=evidence,
        run=run,
        generated=generated,
    )
    await session.flush()
    return WorkInterpretationResult(
        run_id=run.id,
        status=run.status,
        outcome=outcome,
        candidate_count=len(candidates),
        admitted_count=admitted_count,
        exception_count=len(generated),
        predicted_document_kind=run.predicted_document_kind,
        classification_requires_confirmation=run.classification_requires_confirmation,
    )


async def _sync_work_exceptions(
    session,
    *,
    work,
    evidence,
    run,
    generated,
):
    prefix = f"document:{evidence.id}:"
    from cyrenza.models import ProfessionalWorkExceptionRow

    existing = list((await session.scalars(
        select(ProfessionalWorkExceptionRow).where(
            ProfessionalWorkExceptionRow.professional_work_id == work.id,
            ProfessionalWorkExceptionRow.exception_key.like(f"{prefix}%"),
        )
    )).all())
    by_key = {row.exception_key: row for row in existing}
    for suffix, payload in generated.items():
        key = f"{prefix}{suffix}"
        await upsert_work_exception(
            session,
            work=work,
            exception_key=key,
            category=payload["category"],
            responsibility=payload["responsibility"],
            severity=payload["severity"],
            blocking=payload["blocking"],
            title=payload["title"],
            detail=payload["detail"],
            context={
                **dict(payload.get("context") or {}),
                "work_evidence_id": evidence.id,
                "interpretation_run_id": run.id,
            },
            status="open",
        )
    generated_keys = {f"{prefix}{suffix}" for suffix in generated}
    for key, row in by_key.items():
        if key not in generated_keys and row.status == "open":
            await resolve_work_exception(
                session,
                work=work,
                exception=row,
                user_id=None,
                decision="resolved",
                resolution="Resolved by a complete document interpretation run.",
                system_resolution=True,
            )


async def _work_exception(session, *, work_id: str, evidence_id: str, suffix: str):
    from cyrenza.models import ProfessionalWorkExceptionRow

    return await session.scalar(
        select(ProfessionalWorkExceptionRow).where(
            ProfessionalWorkExceptionRow.professional_work_id == work_id,
            ProfessionalWorkExceptionRow.exception_key
            == f"document:{evidence_id}:{suffix}",
        )
    )


async def _record_attempt_failure(
    run_id: str,
    *,
    error: str,
    session_factory,
) -> None:
    async with session_factory() as session:
        run = await session.get(ProfessionalWorkDocumentInterpretationRunRow, run_id)
        if run is None or run.status == "completed":
            return
        run.error = error[:2000]
        if run.attempts >= run.max_attempts:
            run.status = "failed"
            run.outcome = "failed"
            run.next_retry_at = None
            run.completed_at = datetime.now(UTC)
        else:
            run.status = "retrying"
            run.next_retry_at = datetime.now(UTC) + timedelta(
                seconds=min(
                    _BACKOFF_BASE_SECONDS * (2 ** max(0, run.attempts - 1)),
                    _BACKOFF_MAX_SECONDS,
                ),
            )
        await session.commit()


async def recover_work_document_interpretation_runs(
    *,
    session_factory=None,
    stale_after_minutes: int = 15,
    batch_size: int = 25,
) -> int:
    """Recover queued, due or abandoned Work-document runs."""

    if session_factory is None:
        from cyrenza.db import get_worker_session_factory

        session_factory = get_worker_session_factory()
    now = datetime.now(UTC)
    stale_before = now - timedelta(minutes=stale_after_minutes)
    async with session_factory() as session:
        rows = list((await session.scalars(
            select(ProfessionalWorkDocumentInterpretationRunRow)
            .where(
                ProfessionalWorkDocumentInterpretationRunRow.status.in_(_ACTIVE_STATUSES),
                ProfessionalWorkDocumentInterpretationRunRow.attempts
                < ProfessionalWorkDocumentInterpretationRunRow.max_attempts,
                or_(
                    ProfessionalWorkDocumentInterpretationRunRow.status == "queued",
                    and_(
                        ProfessionalWorkDocumentInterpretationRunRow.status == "retrying",
                        or_(
                            ProfessionalWorkDocumentInterpretationRunRow.next_retry_at.is_(None),
                            ProfessionalWorkDocumentInterpretationRunRow.next_retry_at <= now,
                        ),
                    ),
                    and_(
                        ProfessionalWorkDocumentInterpretationRunRow.status == "processing",
                        or_(
                            ProfessionalWorkDocumentInterpretationRunRow.started_at.is_(None),
                            ProfessionalWorkDocumentInterpretationRunRow.started_at <= stale_before,
                        ),
                    ),
                ),
            )
            .order_by(ProfessionalWorkDocumentInterpretationRunRow.created_at)
            .limit(batch_size)
        )).all())
        for row in rows:
            if row.status == "processing":
                row.status = "retrying"
                row.next_retry_at = now
                row.error = "Recovered after an interrupted processing attempt"
        await session.commit()
        run_ids = [row.id for row in rows]
    for run_id in run_ids:
        schedule_work_evidence_interpretation(run_id)
    return len(run_ids)


async def _lock_mutable_work(session, *, work: ProfessionalWorkRow) -> None:
    await session.refresh(work, with_for_update=True)
    if work.status not in {"scoped", "in_progress", "returned"}:
        raise WorkAuthorityConflictError(
            "Return submitted Work for correction before changing its evidence or interpretation",
        )


def _assert_work_evidence(
    work: ProfessionalWorkRow,
    evidence: ProfessionalWorkEvidenceRow,
) -> None:
    if (
        evidence.professional_work_id != work.id
        or evidence.tenant_id != work.tenant_id
        or evidence.workspace_id != work.workspace_id
    ):
        raise ValueError("Professional Work evidence not found")


__all__ = [
    "WorkInterpretationResult",
    "decide_work_document_relationship",
    "enqueue_work_evidence_interpretation",
    "interpret_work_evidence",
    "list_work_facts",
    "process_work_evidence_interpretation",
    "recover_work_document_interpretation_runs",
    "review_work_candidate",
    "schedule_work_evidence_interpretation",
    "serialize_work_fact",
]
