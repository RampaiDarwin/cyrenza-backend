"""APIs for governed CRE document interpretation and evidence review."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.document_classification import (
    classification_requires_confirmation,
    classify_cre_document,
)
from cyrenza.cre.document_interpretation import (
    decide_document_relationship,
    review_candidate_fact,
)
from cyrenza.cre.document_structure import create_or_replace_structure
from cyrenza.cre.evidence_contracts import serialize_evidence_contracts
from cyrenza.models import (
    DealDocumentInterpretationRunRow,
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealRow,
    DocumentCandidateFactRow,
    DocumentCandidateFactSourceRow,
    VaultFileRow,
)

router = APIRouter(tags=["CRE Document Intelligence"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentClassificationRequest(_StrictModel):
    vault_file_id: str = Field(..., min_length=1, max_length=36)
    declared_document_kind: str | None = Field(None, max_length=48)


class CandidateDecision(_StrictModel):
    decision: Literal["approved", "rejected"]


class RelationshipDecision(_StrictModel):
    decision: Literal["confirmed", "rejected"]


class InterpretationQueuedResponse(BaseModel):
    interpretation_run_id: str
    status: Literal["queued"]


class DocumentInterpretationRunResponse(BaseModel):
    interpretation_run_id: str
    deal_document_id: str
    structure_id: str | None = None
    status: str
    attempts: int
    max_attempts: int
    next_retry_at: datetime | None = None
    outcome: str | None = None
    declared_document_kind: str
    predicted_document_kind: str | None = None
    classification_confidence: float | None = None
    classification_candidates: list[dict[str, Any]]
    classification_requires_confirmation: bool
    evidence_contract_kind: str | None = None
    evidence_contract_version: str | None = None
    metrics: dict[str, Any]
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class DocumentInterpretationRunListResponse(BaseModel):
    count: int
    runs: list[DocumentInterpretationRunResponse]


class CandidateFactSourceResponse(BaseModel):
    source_id: str
    canonical_node_id: str
    page_number: int | None = None
    sheet_name: str | None = None
    table_name: str | None = None
    row_label: str | None = None
    column_label: str | None = None
    cell_range: str | None = None
    bounding_box: dict[str, Any] | None = None
    source_locator: dict[str, Any]
    quoted_text: str
    source_hash: str


class CandidateFactResponse(BaseModel):
    candidate_fact_id: str
    interpretation_run_id: str
    canonical_key: str
    scope_type: str
    scope_id: str | None = None
    value: Any
    display_value: str | None = None
    data_type: str
    unit: str | None = None
    currency: str | None = None
    effective_date: date | None = None
    period: dict[str, Any]
    definition: str | None = None
    extraction_method: str
    confidence: float | None = None
    alternatives: list[Any]
    validation_status: str
    validation_findings: list[dict[str, Any]]
    admission_status: Literal[
        "candidate", "admitted", "needs_review", "rejected", "stale",
    ]
    admitted_field_id: str | None = None
    reviewed_by_user_id: str | None = None
    reviewed_at: datetime | None = None
    sources: list[CandidateFactSourceResponse]
    created_at: datetime


class CandidateFactListResponse(BaseModel):
    count: int
    candidates: list[CandidateFactResponse]


class CandidateFactDecisionResponse(BaseModel):
    candidate: CandidateFactResponse


class DocumentRelationshipResponse(BaseModel):
    relationship_id: str
    from_document_id: str
    to_document_id: str
    relationship_type: str
    status: Literal["proposed", "confirmed", "rejected"]
    effective_date: date | None = None
    confidence: float | None = None
    evidence: list[dict[str, Any]]
    rationale: str | None = None
    confirmed_by_user_id: str | None = None
    confirmed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentRelationshipListResponse(BaseModel):
    count: int
    relationships: list[DocumentRelationshipResponse]


class DocumentRelationshipDecisionResponse(BaseModel):
    relationship: DocumentRelationshipResponse


@router.get("/document-evidence-contracts")
async def list_document_evidence_contracts(
    auth: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    contracts = serialize_evidence_contracts()
    return {"count": len(contracts), "contracts": contracts}


@router.post("/document-classifications")
async def classify_vault_document(
    body: DocumentClassificationRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    file_row = await session.get(VaultFileRow, body.vault_file_id)
    if (
        file_row is None
        or file_row.tenant_id != auth.tenant_id
        or file_row.deleted_at is not None
    ):
        raise HTTPException(404, "Vault file not found")
    await require_workspace_member(file_row.workspace_id, auth, session)
    structure, canonical = await create_or_replace_structure(
        session, file_row=file_row,
    )
    predictions = classify_cre_document(
        filename=file_row.filename,
        text=canonical.text,
    )
    await session.commit()
    return {
        "vault_file_id": file_row.id,
        "structure_id": structure.id,
        "structure_status": canonical.status,
        "predictions": [prediction.to_dict() for prediction in predictions],
        "requires_confirmation": classification_requires_confirmation(
            predictions,
            declared_document_kind=body.declared_document_kind,
        ),
    }


@router.post(
    "/deals/{deal_id}/documents/{document_id}/interpret",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=InterpretationQueuedResponse,
)
async def queue_document_interpretation(
    deal_id: str,
    document_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, str]:
    deal, document = await _load_document(
        session, auth=auth, deal_id=deal_id, document_id=document_id,
        min_role="editor",
    )
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    run = DealDocumentInterpretationRunRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        deal_document_id=document.id,
        status="queued",
        declared_document_kind=document.document_kind,
    )
    session.add(run)
    await session.commit()
    from cyrenza.cre.document_processing import schedule_deal_document_processing

    schedule_deal_document_processing(run.id)
    return {"interpretation_run_id": run.id, "status": "queued"}


@router.get(
    "/deals/{deal_id}/documents/{document_id}/interpretations",
    response_model=DocumentInterpretationRunListResponse,
)
async def list_document_interpretations(
    deal_id: str,
    document_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await _load_document(
        session, auth=auth, deal_id=deal_id, document_id=document_id,
    )
    rows = list((await session.scalars(
        select(DealDocumentInterpretationRunRow).where(
            DealDocumentInterpretationRunRow.deal_document_id == document_id,
        ).order_by(DealDocumentInterpretationRunRow.created_at.desc())
    )).all())
    return {"count": len(rows), "runs": [_serialize_run(row) for row in rows]}


@router.get(
    "/deals/{deal_id}/documents/{document_id}/candidate-facts",
    response_model=CandidateFactListResponse,
)
async def list_document_candidate_facts(
    deal_id: str,
    document_id: str,
    admission_status: Literal[
        "candidate", "admitted", "needs_review", "rejected", "stale",
    ] | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await _load_document(
        session, auth=auth, deal_id=deal_id, document_id=document_id,
    )
    query = select(DocumentCandidateFactRow).where(
        DocumentCandidateFactRow.deal_document_id == document_id,
    )
    if admission_status:
        query = query.where(
            DocumentCandidateFactRow.admission_status == admission_status,
        )
    rows = list((await session.scalars(
        query.order_by(DocumentCandidateFactRow.created_at.desc())
    )).all())
    sources = list((await session.scalars(select(DocumentCandidateFactSourceRow).where(
        DocumentCandidateFactSourceRow.candidate_fact_id.in_([row.id for row in rows]),
    ))).all()) if rows else []
    by_fact: dict[str, list[DocumentCandidateFactSourceRow]] = {}
    for source in sources:
        by_fact.setdefault(source.candidate_fact_id, []).append(source)
    return {
        "count": len(rows),
        "candidates": [
            _serialize_candidate(row, by_fact.get(row.id, [])) for row in rows
        ],
    }


@router.patch(
    "/deals/{deal_id}/documents/{document_id}/candidate-facts/{candidate_id}",
    response_model=CandidateFactDecisionResponse,
)
async def decide_candidate_fact(
    deal_id: str,
    document_id: str,
    candidate_id: str,
    body: CandidateDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await _load_document(
        session, auth=auth, deal_id=deal_id, document_id=document_id,
        min_role="editor",
    )
    candidate = await session.get(DocumentCandidateFactRow, candidate_id)
    if (
        candidate is None
        or candidate.tenant_id != auth.tenant_id
        or candidate.deal_id != deal_id
        or candidate.deal_document_id != document_id
    ):
        raise HTTPException(404, "Candidate fact not found")
    try:
        await review_candidate_fact(
            session,
            candidate=candidate,
            decision=body.decision,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(candidate)
    sources = list((await session.scalars(select(DocumentCandidateFactSourceRow).where(
        DocumentCandidateFactSourceRow.candidate_fact_id == candidate.id,
    ))).all())
    return {"candidate": _serialize_candidate(candidate, sources)}


@router.get(
    "/deals/{deal_id}/document-relationships",
    response_model=DocumentRelationshipListResponse,
)
async def list_document_relationships(
    deal_id: str,
    relationship_status: Literal["proposed", "confirmed", "rejected"] | None = Query(
        None, alias="status",
    ),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(session, auth=auth, deal_id=deal_id)
    query = select(DealDocumentRelationshipRow).where(
        DealDocumentRelationshipRow.deal_id == deal.id,
    )
    if relationship_status:
        query = query.where(DealDocumentRelationshipRow.status == relationship_status)
    rows = list((await session.scalars(
        query.order_by(DealDocumentRelationshipRow.created_at.desc())
    )).all())
    return {
        "count": len(rows),
        "relationships": [_serialize_relationship(row) for row in rows],
    }


@router.patch(
    "/deals/{deal_id}/document-relationships/{relationship_id}",
    response_model=DocumentRelationshipDecisionResponse,
)
async def decide_relationship(
    deal_id: str,
    relationship_id: str,
    body: RelationshipDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await _load_deal(session, auth=auth, deal_id=deal_id, min_role="editor")
    relationship = await session.get(DealDocumentRelationshipRow, relationship_id)
    if (
        relationship is None
        or relationship.tenant_id != auth.tenant_id
        or relationship.deal_id != deal_id
    ):
        raise HTTPException(404, "Document relationship not found")
    try:
        await decide_document_relationship(
            session,
            relationship=relationship,
            decision=body.decision,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(relationship)
    return {"relationship": _serialize_relationship(relationship)}


async def _load_deal(
    session,
    *,
    auth: AuthContext,
    deal_id: str,
    min_role: str = "viewer",
) -> DealRow:
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id or deal.status == "archived":
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role=min_role,
    )
    return deal


async def _load_document(
    session,
    *,
    auth: AuthContext,
    deal_id: str,
    document_id: str,
    min_role: str = "viewer",
) -> tuple[DealRow, DealDocumentRow]:
    deal = await _load_deal(
        session, auth=auth, deal_id=deal_id, min_role=min_role,
    )
    document = await session.get(DealDocumentRow, document_id)
    if (
        document is None
        or document.tenant_id != auth.tenant_id
        or document.deal_id != deal.id
    ):
        raise HTTPException(404, "Deal document not found")
    return deal, document


def _serialize_run(row: DealDocumentInterpretationRunRow) -> dict[str, Any]:
    return {
        "interpretation_run_id": row.id,
        "deal_document_id": row.deal_document_id,
        "structure_id": row.structure_id,
        "status": row.status,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "next_retry_at": row.next_retry_at,
        "outcome": row.outcome,
        "declared_document_kind": row.declared_document_kind,
        "predicted_document_kind": row.predicted_document_kind,
        "classification_confidence": row.classification_confidence,
        "classification_candidates": row.classification_candidates or [],
        "classification_requires_confirmation": row.classification_requires_confirmation,
        "evidence_contract_kind": row.evidence_contract_kind,
        "evidence_contract_version": row.evidence_contract_version,
        "metrics": row.metrics or {},
        "error": row.error,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
    }


def _serialize_candidate(
    row: DocumentCandidateFactRow,
    sources: list[DocumentCandidateFactSourceRow],
) -> dict[str, Any]:
    return {
        "candidate_fact_id": row.id,
        "interpretation_run_id": row.interpretation_run_id,
        "canonical_key": row.canonical_key,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "value": row.value,
        "display_value": row.display_value,
        "data_type": row.data_type,
        "unit": row.unit,
        "currency": row.currency,
        "effective_date": row.effective_date,
        "period": row.period or {},
        "definition": row.definition,
        "extraction_method": row.extraction_method,
        "confidence": row.confidence,
        "alternatives": row.alternatives or [],
        "validation_status": row.validation_status,
        "validation_findings": row.validation_findings or [],
        "admission_status": row.admission_status,
        "admitted_field_id": row.admitted_field_id,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "sources": [_serialize_source(source) for source in sources],
        "created_at": row.created_at,
    }


def _serialize_source(row: DocumentCandidateFactSourceRow) -> dict[str, Any]:
    return {
        "source_id": row.id,
        "canonical_node_id": row.canonical_node_id,
        "page_number": row.page_number,
        "sheet_name": row.sheet_name,
        "table_name": row.table_name,
        "row_label": row.row_label,
        "column_label": row.column_label,
        "cell_range": row.cell_range,
        "bounding_box": row.bounding_box,
        "source_locator": row.source_locator or {},
        "quoted_text": row.quoted_text,
        "source_hash": row.source_hash,
    }


def _serialize_relationship(row: DealDocumentRelationshipRow) -> dict[str, Any]:
    return {
        "relationship_id": row.id,
        "from_document_id": row.from_document_id,
        "to_document_id": row.to_document_id,
        "relationship_type": row.relationship_type,
        "status": row.status,
        "effective_date": row.effective_date,
        "confidence": row.confidence,
        "evidence": row.evidence or [],
        "rationale": row.rationale,
        "confirmed_by_user_id": row.confirmed_by_user_id,
        "confirmed_at": row.confirmed_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


__all__ = ["router"]
