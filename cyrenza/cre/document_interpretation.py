"""Governed CRE document interpretation and evidence admission.

The model is never the source of truth here.  Deterministic and model-assisted
extractors emit candidates tied to canonical nodes.  Admission requires a
known contract key, typed value, verified source, adequate coverage and no
conflict with authoritative Deal evidence.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from typing import Any

import structlog
from sqlalchemy import select

from cyrenza.cre.document_classification import (
    classification_requires_confirmation,
    classify_cre_document,
)
from cyrenza.cre.document_structure import (
    CanonicalDocument,
    create_or_replace_structure,
)
from cyrenza.cre.evidence_contracts import (
    EvidenceContract,
    EvidenceFieldSpec,
    evidence_contract,
)
from cyrenza.models import (
    DealDocumentInterpretationRunRow,
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DocumentCandidateFactRow,
    DocumentCandidateFactSourceRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
    VaultFileRow,
)
from cyrenza.tools.vault.table_normalizer import parse_number

logger = structlog.get_logger(__name__)

_ADMISSION_CONFIDENCE = 0.88
_MODEL_ADMISSION_CONFIDENCE = 0.92
_SEMANTIC_HEADER_THRESHOLD = 0.78
_STRICT_LABEL_KEYS = frozenset({
    "lease.tenant_name", "lease.landlord", "lease.premises", "lease.suite",
    "loan.account_number", "loan.borrower", "loan.lender",
    "property.parcel_id", "property.address", "property.name",
})
_PARTY_NAME_KEYS = frozenset({
    "lease.tenant_name",
    "lease.landlord",
    "loan.borrower",
    "loan.lender",
})
_PROFESSIONAL_JUDGMENT_FINDINGS = frozenset(
    {
        "authoritative_value_conflict",
        "professional_interpretation_required",
    }
)
_VERSION_SENSITIVE_KINDS = frozenset(
    {
        "offering_memorandum",
        "rent_roll",
        "operating_statement",
        "appraisal",
        "construction_budget",
        "development_programme",
        "loan_statement",
        "capital_plan",
        "sale_bids",
        "insurance",
        "environmental",
        "property_condition",
        "title",
        "survey",
        "zoning_report",
    }
)

# A deterministic clause fallback is deliberately exceptional. Broad legal
# concepts such as "critical rights", "options" or "assignment" occur across
# hundreds of clauses; turning every lexical hit into a review candidate
# merely transfers extraction noise to the professional. Explicit labels and
# contract-constrained model extraction cover those fields. Financial covenant
# abbreviations are narrow enough to recover deterministically when unlabeled.
_DETERMINISTIC_REVIEW_CLAUSE_KEYS = frozenset({"loan.covenants"})


@dataclass
class CandidateInput:
    canonical_key: str
    value: Any
    display_value: str | None
    data_type: str
    source_node_id: str
    quoted_text: str
    extraction_method: str
    confidence: float
    scope_type: str = "deal"
    scope_id: str | None = None
    unit: str | None = None
    currency: str | None = None
    effective_date: date | None = None
    period: dict[str, Any] = field(default_factory=dict)
    definition: str | None = None
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    additional_sources: tuple[tuple[str, str], ...] = ()
    validation_findings: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class InterpretationResult:
    run_id: str
    status: str
    outcome: str
    candidate_count: int
    admitted_count: int
    exception_count: int
    predicted_document_kind: str | None
    classification_requires_confirmation: bool
    error: str | None = None


@dataclass(frozen=True)
class RelationshipInferenceResult:
    rows: tuple[DealDocumentRelationshipRow, ...]
    ambiguous: bool = False
    alternatives: tuple[dict[str, Any], ...] = ()


async def interpret_deal_document(
    deal_document_id: str,
    *,
    session_factory=None,
    run_id: str | None = None,
    extraction: dict[str, Any] | None = None,
    model_candidates: list[dict[str, Any]] | None = None,
    allow_model: bool = True,
) -> InterpretationResult:
    """Interpret one Deal document and always leave a durable terminal run."""
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory

        session_factory = get_worker_session_factory()
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, deal_document_id)
        if document is None:
            return InterpretationResult(
                run_id="",
                status="failed",
                outcome="not_found",
                candidate_count=0,
                admitted_count=0,
                exception_count=0,
                predicted_document_kind=None,
                classification_requires_confirmation=True,
                error="Deal document not found",
            )
        run = await session.get(DealDocumentInterpretationRunRow, run_id) if run_id else None
        if run is not None and run.deal_document_id != document.id:
            run = None
        if run is None:
            run = DealDocumentInterpretationRunRow(
                tenant_id=document.tenant_id,
                workspace_id=document.workspace_id,
                deal_id=document.deal_id,
                deal_document_id=document.id,
                status="processing",
                attempts=1,
                started_at=datetime.now(UTC),
                declared_document_kind=document.document_kind,
            )
            session.add(run)
        else:
            run.status = "processing"
            if run.attempts == 0:
                run.attempts = 1
            if run.started_at is None:
                run.started_at = datetime.now(UTC)
        await session.commit()
        try:
            result = await _interpret(
                session,
                document=document,
                run=run,
                extraction=extraction,
                model_candidates=model_candidates,
                allow_model=allow_model,
            )
            await session.commit()
            return result
        # rationale: every interpreter failure must become a durable terminal run and production exception
        # rationale: provider, transport, and response parsing failures are batch-local and must become explicit coverage failures
        except Exception as exc:
            logger.exception(
                "cre_document_interpretation_failed",
                deal_document_id=deal_document_id,
                error=str(exc),
            )
            run.status = "failed"
            run.outcome = "failed"
            run.error = str(exc)[:2000]
            run.completed_at = datetime.now(UTC)
            await _sync_interpretation_exceptions(
                session,
                document=document,
                run=run,
                generated={
                    "interpretation:failure": {
                        "category": "interpretation_failure",
                        "route": "system_production",
                        "severity": "high",
                        "title": "Document interpretation failed",
                        "detail": str(exc)[:1000],
                        "context": {},
                    },
                },
            )
            await session.commit()
            return InterpretationResult(
                run_id=run.id,
                status="failed",
                outcome="failed",
                candidate_count=0,
                admitted_count=0,
                exception_count=1,
                predicted_document_kind=run.predicted_document_kind,
                classification_requires_confirmation=(run.classification_requires_confirmation),
                error=run.error,
            )


async def _interpret(
    session,
    *,
    document: DealDocumentRow,
    run: DealDocumentInterpretationRunRow,
    extraction: dict[str, Any] | None,
    model_candidates: list[dict[str, Any]] | None,
    allow_model: bool,
) -> InterpretationResult:
    file_row = await session.get(VaultFileRow, document.vault_file_id)
    if file_row is None:
        raise RuntimeError("Canonical Vault source no longer exists")
    if document.relevance_status == "irrelevant":
        contract = evidence_contract(document.document_kind)
        run.evidence_contract_kind = contract.document_kind
        run.evidence_contract_version = contract.version
        run.classification_requires_confirmation = False
        return await _complete_run(
            session,
            document=document,
            run=run,
            outcome="irrelevant",
            candidates=[],
            admitted_count=0,
            generated_exceptions={},
            metrics={
                "relevance": {
                    "status": "irrelevant",
                    "reason": document.relevance_reason,
                    "reviewed_by_user_id": document.relevance_reviewed_by_user_id,
                    "reviewed_at": (
                        document.relevance_reviewed_at.isoformat() if document.relevance_reviewed_at else None
                    ),
                },
            },
        )
    structure_row, canonical = await create_or_replace_structure(
        session,
        file_row=file_row,
        extraction=extraction,
    )
    run.structure_id = structure_row.id
    predictions = classify_cre_document(
        filename=file_row.filename,
        text=canonical.text,
    )
    top = predictions[0] if predictions else None
    requires_confirmation = classification_requires_confirmation(
        predictions,
        declared_document_kind=document.document_kind,
    )
    run.predicted_document_kind = top.document_kind if top else None
    run.classification_confidence = top.confidence if top else None
    run.classification_candidates = [item.to_dict() for item in predictions]
    run.classification_requires_confirmation = requires_confirmation

    selected_kind = document.document_kind
    if selected_kind == "other" and top and top.document_kind != "other":
        selected_kind = top.document_kind
    contract = evidence_contract(selected_kind)
    run.evidence_contract_kind = contract.document_kind
    run.evidence_contract_version = contract.version
    generated_exceptions: dict[str, dict[str, Any]] = {}

    if canonical.status in {"unsupported", "unreadable"}:
        outcome = canonical.status
        generated_exceptions[f"interpretation:{outcome}"] = {
            "category": outcome,
            "route": "system_production",
            "severity": "high",
            "title": ("Unsupported document format" if outcome == "unsupported" else "Document is unreadable"),
            "detail": canonical.error or "No reliable document content was recovered.",
            "context": canonical.metrics,
        }
        return await _complete_run(
            session,
            document=document,
            run=run,
            outcome=outcome,
            candidates=[],
            admitted_count=0,
            generated_exceptions=generated_exceptions,
            metrics={"structure": canonical.metrics},
        )

    if requires_confirmation and (
        document.document_kind == "other" or (top and top.document_kind != document.document_kind)
    ):
        generated_exceptions["interpretation:classification"] = {
            "category": "classification_required",
            "route": "client_evidence",
            "severity": "high",
            "title": "Document classification requires confirmation",
            "detail": (
                f"Declared as {document.document_kind}; Cyrenza predicts {top.document_kind if top else 'unknown'}."
            ),
            "context": {
                "declared_document_kind": document.document_kind,
                "predictions": run.classification_candidates,
            },
        }
        return await _complete_run(
            session,
            document=document,
            run=run,
            outcome="classification_required",
            candidates=[],
            admitted_count=0,
            generated_exceptions=generated_exceptions,
            metrics={"structure": canonical.metrics},
        )

    candidates = _extract_deterministic_candidates(canonical, contract)
    model_metrics: dict[str, Any] = {
        "attempted": False,
        "source_node_count": 0,
        "batch_count": 0,
        "completed_batch_count": 0,
        "failed_batch_count": 0,
    }
    if model_candidates is not None:
        candidates.extend(
            _parse_model_candidates(
                model_candidates,
                canonical=canonical,
                contract=contract,
            )
        )
        model_metrics = {
            **model_metrics,
            "attempted": True,
            "provided_by_caller": True,
            "completed_batch_count": 1,
            "batch_count": 1,
        }
    elif allow_model and contract.extraction_mode in {"long_form", "mixed", "layout"}:
        model_extraction, model_metrics = await _extract_model_candidates(
            canonical,
            contract,
        )
        candidates.extend(model_extraction)
    _bind_candidate_scopes(candidates, contract)
    candidates = _deduplicate_candidates(candidates)
    persisted = await _persist_and_validate_candidates(
        session,
        document=document,
        run=run,
        canonical=canonical,
        contract=contract,
        candidates=candidates,
    )
    _apply_cross_candidate_checks(persisted)
    admitted_count = 0
    for candidate, sources, spec in persisted:
        if candidate.validation_status != "passed":
            continue
        admitted = await _admit_candidate(
            session,
            candidate=candidate,
            sources=sources,
            spec=spec,
        )
        admitted_count += int(admitted)

    observed_keys = {candidate.canonical_key for candidate, _sources, _spec in persisted}
    missing_required = sorted(contract.required_keys - observed_keys)
    if missing_required:
        generated_exceptions["interpretation:required_coverage"] = {
            "category": "required_evidence_missing",
            "route": "system_production",
            "severity": "high",
            "title": "Required document evidence was not recovered",
            "detail": "Missing required evidence: " + ", ".join(missing_required),
            "context": {
                "contract_kind": contract.document_kind,
                "contract_version": contract.version,
                "missing_keys": missing_required,
            },
        }
    review_candidates = [
        candidate for candidate, _sources, _spec in persisted if candidate.validation_status == "requires_review"
    ]
    if review_candidates:
        generated_exceptions["interpretation:candidate_review"] = {
            "category": "candidate_review",
            "route": _candidate_exception_route(review_candidates),
            "severity": "medium",
            "title": f"{len(review_candidates)} extracted fact(s) require review",
            "detail": "Material ambiguity or a conflicting authoritative value prevents admission.",
            "context": {
                "candidate_ids": [candidate.id for candidate in review_candidates[:100]],
                "keys": sorted({candidate.canonical_key for candidate in review_candidates}),
            },
        }
    if canonical.status == "partial":
        generated_exceptions["interpretation:partial_source"] = {
            "category": "partial_source",
            "route": "system_production",
            "severity": "high",
            "title": "Document extraction is incomplete",
            "detail": "One or more pages or structural nodes could not be recovered.",
            "context": canonical.metrics,
        }
    if model_metrics.get("failed_batch_count"):
        failed = int(model_metrics["failed_batch_count"])
        total = int(model_metrics.get("batch_count") or failed)
        generated_exceptions["interpretation:model_extraction_coverage"] = {
            "category": "model_extraction_incomplete",
            "route": "system_production",
            "severity": "high" if failed == total else "medium",
            "title": "Semantic document extraction is incomplete",
            "detail": f"{failed} of {total} semantic extraction batch(es) failed.",
            "context": model_metrics,
        }
    if not persisted:
        generated_exceptions["interpretation:no_material_evidence"] = {
            "category": "no_material_evidence",
            "route": "system_production",
            "severity": "medium",
            "title": "No contract evidence was extracted",
            "detail": "The document was readable but produced no contract-conforming candidates.",
            "context": {"contract_kind": contract.document_kind},
        }

    relationship_inference = await infer_document_relationships(
        session,
        document=document,
        contract=contract,
        candidates=[candidate for candidate, _sources, _spec in persisted],
    )
    if relationship_inference.ambiguous:
        generated_exceptions["interpretation:relationship_ambiguity"] = {
            "category": "document_relationship_ambiguous",
            "route": "professional_judgment",
            "severity": "high",
            "title": "Controlling document relationship is ambiguous",
            "detail": (
                "Cyrenza found multiple possible controlling documents and "
                "will not choose one without subject-specific evidence."
            ),
            "context": {
                "document_id": document.id,
                "alternatives": list(relationship_inference.alternatives),
            },
        }
    outcome = "interpreted_with_exceptions" if generated_exceptions else "interpreted"
    required_coverage = (
        len(contract.required_keys & observed_keys) / len(contract.required_keys) if contract.required_keys else 1.0
    )
    return await _complete_run(
        session,
        document=document,
        run=run,
        outcome=outcome,
        candidates=[candidate for candidate, _sources, _spec in persisted],
        admitted_count=admitted_count,
        generated_exceptions=generated_exceptions,
        metrics={
            "structure": canonical.metrics,
            "candidate_count": len(persisted),
            "admitted_count": admitted_count,
            "review_candidate_count": len(review_candidates),
            "required_field_count": len(contract.required_keys),
            "required_field_coverage": round(required_coverage, 6),
            "missing_required_keys": missing_required,
            "model_extraction": model_metrics,
            "document_relationships": {
                "proposed_count": len(relationship_inference.rows),
                "ambiguous": relationship_inference.ambiguous,
                "alternatives": list(relationship_inference.alternatives),
            },
            "extraction_methods": sorted({candidate.extraction_method for candidate, _sources, _spec in persisted}),
        },
    )


async def _complete_run(
    session,
    *,
    document,
    run,
    outcome,
    candidates,
    admitted_count,
    generated_exceptions,
    metrics,
) -> InterpretationResult:
    run.status = "completed"
    run.next_retry_at = None
    run.outcome = outcome
    run.metrics = metrics
    run.error = None
    run.completed_at = datetime.now(UTC)
    await _sync_interpretation_exceptions(
        session,
        document=document,
        run=run,
        generated=generated_exceptions,
    )
    metadata = dict(document.metadata_ or {})
    metadata["document_interpretation"] = {
        "run_id": run.id,
        "outcome": outcome,
        "predicted_document_kind": run.predicted_document_kind,
        "classification_confidence": run.classification_confidence,
        "classification_requires_confirmation": (run.classification_requires_confirmation),
        "evidence_contract_kind": run.evidence_contract_kind,
        "evidence_contract_version": run.evidence_contract_version,
        "metrics": metrics,
    }
    document.metadata_ = metadata
    if document.extraction_status in {"pending", "not_applicable", "requires_advanced"}:
        document.extraction_status = {
            "interpreted": "extracted",
            "interpreted_with_exceptions": "needs_review",
            "classification_required": "needs_classification",
            "unsupported": "requires_advanced",
            "unreadable": "failed",
            "irrelevant": "not_applicable",
        }.get(outcome, document.extraction_status)
    await session.flush()
    return InterpretationResult(
        run_id=run.id,
        status=run.status,
        outcome=outcome,
        candidate_count=len(candidates),
        admitted_count=admitted_count,
        exception_count=len(generated_exceptions),
        predicted_document_kind=run.predicted_document_kind,
        classification_requires_confirmation=run.classification_requires_confirmation,
    )


def _extract_deterministic_candidates(
    canonical: CanonicalDocument,
    contract: EvidenceContract,
) -> list[CandidateInput]:
    candidates = _extract_table_candidates(canonical, contract)
    candidates.extend(_extract_narrative_candidates(canonical, contract))
    if contract.document_kind == "lease":
        from cyrenza.cre.lease_economics import extract_lease_economics

        candidates.extend(
            CandidateInput(
                canonical_key=item.canonical_key,
                value=item.value,
                display_value=item.display_value,
                data_type=item.data_type,
                source_node_id=item.source.node_id,
                quoted_text=item.source.quoted_text,
                extraction_method=item.extraction_method,
                confidence=item.confidence,
                currency=item.currency,
                effective_date=item.effective_date,
                period=item.period,
                additional_sources=tuple(
                    (source.node_id, source.quoted_text)
                    for source in item.additional_sources
                ),
                validation_findings=list(item.validation_findings),
            )
            for item in extract_lease_economics(canonical)
        )
    return candidates


def _extract_table_candidates(
    canonical: CanonicalDocument,
    contract: EvidenceContract,
) -> list[CandidateInput]:
    result: list[CandidateInput] = []
    table_nodes = [node for node in canonical.nodes if node.get("kind") == "table"]
    for table in table_nodes:
        headers = list((table.get("attributes") or {}).get("headers") or [])
        mapping = _semantic_header_mapping(headers, contract)
        if not mapping:
            continue
        prefix = f"{table['id']}:row:"
        cells = [
            node
            for node in canonical.nodes
            if node.get("kind") == "table_cell" and str(node.get("parent_id") or "").startswith(prefix)
        ]
        for cell in cells:
            locator = dict(cell.get("locator") or {})
            header = str(locator.get("column_label") or "")
            matched = mapping.get(header)
            if matched is None:
                continue
            spec, mapping_confidence = matched
            value, display, currency = _coerce_value(cell.get("text"), spec)
            if value is None:
                continue
            result.append(
                CandidateInput(
                    canonical_key=spec.key,
                    value=value,
                    display_value=display,
                    data_type=spec.data_type,
                    source_node_id=str(cell["id"]),
                    quoted_text=str(cell.get("text") or ""),
                    extraction_method="semantic_table",
                    confidence=min(0.97, 0.78 + mapping_confidence * 0.19),
                    scope_type="document_row",
                    scope_id=str(cell.get("parent_id") or ""),
                    unit=spec.unit,
                    currency=currency,
                )
            )
    return result


def _semantic_header_mapping(
    headers: list[Any],
    contract: EvidenceContract,
) -> dict[str, tuple[EvidenceFieldSpec, float]]:
    proposals: list[tuple[float, str, EvidenceFieldSpec]] = []
    for raw_header in headers:
        header = str(raw_header or "").strip()
        if not header:
            continue
        ranked = sorted(
            [
                (
                    max(_text_similarity(header, alias) for alias in spec.aliases),
                    spec,
                )
                for spec in contract.fields
            ],
            key=lambda item: item[0],
        )
        best_score, best_spec = ranked[-1]
        runner_up = ranked[-2][0] if len(ranked) > 1 else 0.0
        if best_score >= _SEMANTIC_HEADER_THRESHOLD and best_score - runner_up >= 0.08:
            proposals.append((best_score, header, best_spec))
    # One source per target. Ambiguous duplicate target proposals keep only the
    # strongest and never create a permanent mapping.
    selected: dict[str, tuple[str, float]] = {}
    for score, header, spec in proposals:
        current = selected.get(spec.key)
        if current is None or score > current[1]:
            selected[spec.key] = (header, score)
    return {
        header: (field_spec, score)
        for key, (header, score) in selected.items()
        if (field_spec := contract.field(key)) is not None
    }


def _text_similarity(left: str, right: str) -> float:
    left_norm = _normalize(left)
    right_norm = _normalize(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    left_tokens = set(left_norm.split())
    right_tokens = set(right_norm.split())
    jaccard = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
    sequence = SequenceMatcher(None, left_norm, right_norm).ratio()
    containment = (
        min(len(left_norm), len(right_norm)) / max(len(left_norm), len(right_norm))
        if left_norm in right_norm or right_norm in left_norm
        else 0.0
    )
    return max(jaccard, sequence * 0.92, containment * 0.95)


def _extract_narrative_candidates(
    canonical: CanonicalDocument,
    contract: EvidenceContract,
) -> list[CandidateInput]:
    result: list[CandidateInput] = []
    established_identity_keys: set[str] = set()
    pages_with_regions = {str(node.get("parent_id")) for node in canonical.nodes if node.get("kind") == "region"}
    nodes = [
        node
        for node in canonical.nodes
        if (
            node.get("kind")
            in {
                "region",
                "paragraph",
                "text_block",
                "speaker_notes",
                "email_header",
                "email_body",
                "comment",
                "footnote",
                "endnote",
            }
            or (node.get("kind") == "page" and str(node.get("id")) not in pages_with_regions)
        )
        and str(node.get("text") or "").strip()
    ]
    for node in nodes:
        text = str(node.get("text") or "")
        for spec in contract.fields:
            if spec.key in established_identity_keys:
                continue
            matches = _find_labeled_values(text, spec)
            if (
                not matches
                and spec.data_type == "list"
                and spec.requires_professional_review
                and spec.key in _DETERMINISTIC_REVIEW_CLAUSE_KEYS
            ):
                clause = _find_material_clause(text, spec)
                matches = [clause] if clause else []
            for raw_value, quote in matches:
                value, display, currency = _coerce_value(raw_value, spec)
                if value is None:
                    continue
                result.append(CandidateInput(
                    canonical_key=spec.key,
                    value=value,
                    display_value=display,
                    data_type=spec.data_type,
                    source_node_id=str(node["id"]),
                    quoted_text=quote,
                    extraction_method="deterministic_labeled_text",
                    confidence=0.90,
                    unit=spec.unit,
                    currency=currency,
                ))
                if spec.key in _STRICT_LABEL_KEYS:
                    established_identity_keys.add(spec.key)
                    break
    return result


def _find_material_clause(
    text: str,
    spec: EvidenceFieldSpec,
) -> tuple[str, str] | None:
    """Recover a review-only clause without pretending to interpret it.

    A covenant or legal right may be expressed as prose (for example,
    ``Minimum DSCR shall be 1.25x``) rather than ``Label: value``.  Preserving
    the complete clause as a candidate gives the professional the evidence;
    the contract's review flag still prevents automatic admission.
    """
    aliases = [_normalize(alias) for alias in spec.aliases if len(_normalize(alias)) >= 4]
    segments = [segment.strip() for segment in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])", text) if segment.strip()]
    for segment in segments:
        normalized = _normalize(segment)
        if len(normalized.split()) < 3:
            continue
        if any(_contains_normalized_phrase(normalized, alias) for alias in aliases):
            return segment, segment
    return None


def _contains_normalized_phrase(text: str, phrase: str) -> bool:
    """Match contract vocabulary as complete normalized tokens.

    Substring matching made a concept such as exclusive match ordinary words
    such as exclusively throughout a lease. Professional-review routing still
    preserves genuine clauses without treating morphological fragments as the
    requested legal concept.
    """
    if not text or not phrase:
        return False
    return re.search(
        rf"(?:^|\s){re.escape(phrase)}(?:$|\s)",
        text,
    ) is not None


def _find_labeled_value(
    text: str,
    spec: EvidenceFieldSpec,
) -> tuple[str, str] | None:
    matches = _find_labeled_values(text, spec)
    return matches[0] if matches else None


def _find_labeled_values(text: str, spec: EvidenceFieldSpec) -> list[tuple[str, str]]:
    matches: list[tuple[int, int, str, str]] = []
    for alias in sorted(spec.aliases, key=len, reverse=True):
        if len(_normalize(alias)) < 3:
            continue
        label = re.escape(alias).replace(r"\ ", r"\s+")
        value_pattern = _value_pattern(spec.data_type)
        separator = (
            r"(?:[:=\-]|\bis\b|\bof\b|\bmeans\b|\bshall\s+be\b)\s*"
            if spec.data_type in {"text", "list"}
            else r"(?:[:=\-]|\bis\b|\bof\b|\bmeans\b|\bshall\s+be\b)?\s*"
        )
        if spec.key in _STRICT_LABEL_KEYS:
            # Party and subject nouns recur throughout contracts ("Tenant
            # shall...", "Premises are..."). Deterministic admission requires
            # an actual label; broader semantic identity remains model-assisted.
            separator = r"(?:[:=])\s*"
        if spec.data_type == "list" and spec.requires_professional_review:
            # "Minimum DSCR shall be 1.25x" is an obligation, not a list
            # whose value is just "1.25x". Preserve the complete clause.
            separator = r"(?:[:=\-]|\bis\b|\bof\b)\s*"
        prefix = r"^\s*" if spec.key in _STRICT_LABEL_KEYS else r"(?<!\w)"
        if spec.requires_professional_review:
            # Deterministic extraction may preserve an explicitly labelled
            # review item, but it must not turn every occurrence of generic
            # legal vocabulary into labour for the professional. Unlabelled
            # clauses are handled by the narrow fallback above or by the
            # contract-constrained model extractor.
            prefix = r"^\s*"
            separator = r"(?:[:=])\s*"
        pattern = re.compile(
            rf"{prefix}(?P<label>{label})[\"”]?\s*(?:\([^\n)]{{1,40}}\))?\s*"
            rf"{separator}(?P<value>{value_pattern})",
            re.IGNORECASE | re.MULTILINE,
        )
        for match in pattern.finditer(text):
            if any(match.start() < end and start < match.end() for start, end, _, _ in matches):
                continue
            matches.append((match.start(), match.end(), match.group("value").strip(), match.group(0).strip()))
    return [(value, quote) for _, _, value, quote in sorted(matches)]


def _value_pattern(data_type: str) -> str:
    if data_type == "money":
        return r"(?:USD|EUR|GBP|ZAR|R|\$|€|£)?\s*\(?[\d][\d ,.']*(?:\.\d+)?\)?"
    if data_type == "percentage":
        return r"[\d]+(?:\.\d+)?\s*%"
    if data_type == "date":
        return (
            r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),?\s+)?(?:"
            r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|"
            r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
            r"\d{1,2}\s+[A-Za-z]+\s+\d{4}|"
            r"[A-Za-z]+\s+\d{1,2},?\s+\d{4})"
            r"(?:\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:[+-]\d{4}|[A-Z]{2,5})?)?"
        )
    if data_type in {"integer", "decimal"}:
        return r"[\d][\d ,.']*(?:\.\d+)?"
    if data_type == "boolean":
        return r"(?:yes|no|true|false)"
    return r"[^|;\n]{2,160}"


def _coerce_value(
    raw: Any,
    spec: EvidenceFieldSpec,
) -> tuple[Any | None, str | None, str | None]:
    if spec.data_type == "list" and isinstance(raw, list):
        values = [str(value).strip() for value in raw if str(value).strip()]
        return (values, "; ".join(values), None) if values else (None, None, None)
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None, None, None
    if spec.key in _PARTY_NAME_KEYS:
        # SEC exhibit tables commonly leave a delimiter comma after the legal
        # entity name. Preserve punctuation within the name while removing
        # only separator punctuation at the field boundary.
        text = text.rstrip(" ,;")
    currency = _currency(text)
    if spec.data_type == "money":
        number = parse_number(text)
        return (float(number), text, currency) if number is not None and math.isfinite(float(number)) else (None, text, currency)
    if spec.data_type in {"decimal", "percentage"}:
        number = parse_number(text)
        if number is None:
            return None, text, currency
        value = Decimal(str(number))
        if not value.is_finite():
            return None, text, currency
        if spec.data_type == "percentage" and ("%" in text or abs(value) > 1):
            value /= Decimal("100")
        return float(value), text, currency
    if spec.data_type == "integer":
        number = parse_number(text)
        if number is None or not math.isfinite(float(number)) or Decimal(str(number)) != Decimal(str(number)).to_integral_value():
            return None, text, currency
        return int(number), text, currency
    if spec.data_type == "boolean":
        normalized = _normalize(text)
        if normalized in {"yes", "true", "1"}:
            return True, text, currency
        if normalized in {"no", "false", "0"}:
            return False, text, currency
        return None, text, currency
    if spec.data_type == "date":
        parsed = _parse_date(text)
        return (parsed.isoformat(), text, currency) if parsed else (None, text, currency)
    if spec.data_type == "list":
        return [text], text, currency
    return text, text, currency


def _parse_date(value: str) -> date | None:
    candidate = re.sub(r"\s+", " ", value.replace(",", " ")).strip()
    for pattern in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d-%m-%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d %Y",
        "%B %d %Y",
    ):
        try:
            return datetime.strptime(candidate, pattern).date()
        except ValueError:
            continue
    try:
        parsed = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError, OverflowError):
        parsed = None
    if parsed is not None:
        return parsed.date()
    return None


def _currency(value: str) -> str | None:
    upper = value.upper()
    if "USD" in upper or "$" in value:
        return "USD"
    if "EUR" in upper or "€" in value:
        return "EUR"
    if "GBP" in upper or "£" in value:
        return "GBP"
    if "ZAR" in upper or re.search(r"(?:^|\s)R\s*\d", value):
        return "ZAR"
    return None


async def _extract_model_candidates(
    canonical: CanonicalDocument,
    contract: EvidenceContract,
) -> tuple[list[CandidateInput], dict[str, Any]]:
    """Extract every eligible node in explicit, independently measured batches."""
    selected_nodes = _model_source_nodes(canonical)
    batches = _batch_model_nodes(selected_nodes)
    result: list[CandidateInput] = []
    failures: list[dict[str, Any]] = []
    for position, batch in enumerate(batches, start=1):
        try:
            result.extend(
                await _extract_model_candidate_batch(
                    canonical=canonical,
                    contract=contract,
                    selected_nodes=batch,
                )
            )
        # rationale: provider, transport, and response parsing failures are batch-local and must become explicit coverage failures
        except Exception as exc:
            failures.append(
                {
                    "batch": position,
                    "node_count": len(batch),
                    "first_node_id": batch[0]["id"] if batch else None,
                    "last_node_id": batch[-1]["id"] if batch else None,
                    "error": f"{type(exc).__name__}: {exc}"[:500],
                }
            )
            logger.info(
                "document_model_extraction_batch_failed",
                batch=position,
                batch_count=len(batches),
                error=str(exc)[:200],
            )
    metrics = {
        "attempted": bool(batches),
        "source_node_count": len(selected_nodes),
        "batch_count": len(batches),
        "completed_batch_count": len(batches) - len(failures),
        "failed_batch_count": len(failures),
        "covered_node_count": sum(
            len(batch)
            for index, batch in enumerate(batches, start=1)
            if index not in {item["batch"] for item in failures}
        ),
        "failures": failures,
    }
    return _deduplicate_candidates(result), metrics


def _model_source_nodes(canonical: CanonicalDocument) -> list[dict[str, str]]:
    """Select atomic readable nodes without page/region duplication."""
    parent_ids = {str(node.get("parent_id")) for node in canonical.nodes if node.get("parent_id")}
    eligible = {
        "page",
        "region",
        "paragraph",
        "table_row",
        "text_block",
        "speaker_notes",
        "email_header",
        "email_body",
        "comment",
        "footnote",
        "endnote",
        "section",
        "clause",
        "defined_term",
        "exhibit",
        "cross_reference",
    }
    selected: list[dict[str, str]] = []
    seen_text: set[tuple[str, str]] = set()
    for node in canonical.nodes:
        node_id = str(node.get("id") or "")
        kind = str(node.get("kind") or "")
        text = str(node.get("text") or "").strip()
        if kind not in eligible or not node_id or not text:
            continue
        if kind == "page" and node_id in parent_ids:
            continue
        signature = (kind, text)
        if signature in seen_text:
            continue
        seen_text.add(signature)
        selected.append({"id": node_id, "kind": kind, "text": text})
    return selected


def _batch_model_nodes(
    nodes: list[dict[str, str]],
    *,
    max_nodes: int = 300,
    max_characters: int = 85_000,
) -> list[list[dict[str, str]]]:
    """Chunk all nodes without dropping tail content or splitting a node."""
    batches: list[list[dict[str, str]]] = []
    current: list[dict[str, str]] = []
    current_size = 0
    for node in nodes:
        node_size = len(json.dumps(node, ensure_ascii=False))
        if current and (len(current) >= max_nodes or current_size + node_size > max_characters):
            batches.append(current)
            current = []
            current_size = 0
        current.append(node)
        current_size += node_size
    if current:
        batches.append(current)
    return batches


async def _extract_model_candidate_batch(
    *,
    canonical: CanonicalDocument,
    contract: EvidenceContract,
    selected_nodes: list[dict[str, str]],
) -> list[CandidateInput]:
    """Run one schema-constrained semantic extraction batch."""
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import BACKGROUND_MODEL, get_model

    contract_payload = {
        "document_kind": contract.document_kind,
        "fields": [field.to_dict() for field in contract.fields],
        "authority_rules": list(contract.authority_rules),
    }
    system = (
        "You extract candidate evidence from commercial real estate documents. "
        "Use ONLY contract keys and ONLY the supplied canonical node IDs. Never "
        "infer a value that is not explicit. Return a JSON array. Each object: "
        "canonical_key, value, source_node_id, quoted_text, confidence, optional "
        "scope_id, unit, currency, effective_date, definition, alternatives. "
        "quoted_text must occur verbatim in the cited node. Return [] when absent."
    )
    user = json.dumps({"contract": contract_payload, "nodes": selected_nodes})
    model = get_model(BACKGROUND_MODEL)
    events, _, _ = await stream_with_fallback(
        model=model,
        system_prompt=system,
        messages=[{"role": "user", "content": user}],
        tools=None,
        temperature=0.0,
        max_tokens=6000,
        egress_purpose="document_interpretation",
    )
    parts: list[str] = []
    async for event in events:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    raw = "".join(parts).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", raw, re.DOTALL)
    payload = json.loads(fenced.group(1) if fenced else raw)
    return _parse_model_candidates(
        payload if isinstance(payload, list) else [],
        canonical=canonical,
        contract=contract,
    )


def _parse_model_candidates(
    payload: list[dict[str, Any]],
    *,
    canonical: CanonicalDocument,
    contract: EvidenceContract,
) -> list[CandidateInput]:
    by_id = canonical.by_id
    result = []
    for item in payload[:1000]:
        if not isinstance(item, dict):
            continue
        key = str(item.get("canonical_key") or "")
        spec = contract.field(key)
        node_id = str(item.get("source_node_id") or "")
        node = by_id.get(node_id)
        quote = str(item.get("quoted_text") or "").strip()
        if spec is None or node is None or not quote:
            continue
        value, display, detected_currency = _coerce_value(item.get("value"), spec)
        if value is None:
            continue
        try:
            confidence = max(0.0, min(1.0, float(item.get("confidence") or 0.0)))
        except (TypeError, ValueError):
            confidence = 0.0
        source_scope_type, source_scope_id = _source_node_scope(node)
        result.append(
            CandidateInput(
                canonical_key=key,
                value=value,
                display_value=display,
                data_type=spec.data_type,
                source_node_id=node_id,
                quoted_text=quote,
                extraction_method="model_contract",
                confidence=confidence,
                scope_type=source_scope_type,
                scope_id=source_scope_id,
                unit=str(item.get("unit") or spec.unit or "") or None,
                currency=str(item.get("currency") or detected_currency or "") or None,
                effective_date=_parse_date(str(item.get("effective_date") or "")),
                definition=str(item.get("definition") or "") or None,
                alternatives=list(item.get("alternatives") or [])[:20],
            )
        )
    return result


_SUBJECT_IDENTITIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "lease": (
        "lease",
        ("lease.tenant_name", "lease.premises", "lease.suite"),
    ),
    "lease_amendment": (
        "lease",
        ("lease.tenant_name", "lease.premises", "lease.suite"),
    ),
    "lease_proposal": (
        "lease",
        ("lease.tenant_name", "lease.premises"),
    ),
    "heads_of_terms": (
        "lease",
        ("lease.tenant_name", "lease.premises"),
    ),
    "loan_agreement": (
        "loan",
        ("loan.account_number", "loan.borrower", "loan.lender"),
    ),
    "loan_statement": (
        "loan",
        ("loan.account_number", "loan.borrower", "loan.lender"),
    ),
    "default_notice": (
        "loan",
        ("loan.account_number", "loan.borrower", "loan.lender"),
    ),
    "covenant_compliance": (
        "loan",
        ("loan.account_number", "loan.borrower", "loan.lender"),
    ),
    "modification_proposal": (
        "loan",
        ("loan.account_number", "loan.borrower", "loan.lender"),
    ),
    "appraisal": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
    "environmental": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
    "property_condition": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
    "survey": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
    "zoning_report": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
    "tax_statement": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
    "offering_memorandum": (
        "property",
        ("property.parcel_id", "property.address", "property.name"),
    ),
}


def _bind_candidate_scopes(
    candidates: list[CandidateInput],
    contract: EvidenceContract,
) -> None:
    """Bind narrative facts to a deterministic subject, never a model ID."""
    identity = _SUBJECT_IDENTITIES.get(contract.document_kind)
    if identity is None:
        return
    subject_type, identity_keys = identity
    values: list[tuple[str, str]] = []
    for key in identity_keys:
        matches = sorted(
            {
                _normalize(str(candidate.value))
                for candidate in candidates
                if candidate.canonical_key == key
                and candidate.scope_type != "document_row"
                and _normalize(str(candidate.value))
            }
        )
        if matches:
            if len(matches) > 1:
                for candidate in candidates:
                    if candidate.scope_type != "document_row":
                        candidate.scope_type = "unresolved_subject"
                        candidate.scope_id = None
                return
            values.append((key, "|".join(matches)))
    if not values:
        return
    signature = json.dumps(values, separators=(",", ":"), ensure_ascii=True)
    subject_id = f"{subject_type}:{hashlib.sha256(signature.encode()).hexdigest()[:24]}"
    for candidate in candidates:
        if candidate.scope_type == "document_row":
            continue
        candidate.scope_type = subject_type
        candidate.scope_id = subject_id


def _source_node_scope(node: dict[str, Any]) -> tuple[str, str | None]:
    """Derive repeated-row scope from canonical structure, never model output."""
    if node.get("kind") == "table_cell":
        parent = str(node.get("parent_id") or "")
        return ("document_row", parent) if parent else ("deal", None)
    if node.get("kind") == "table_row":
        return "document_row", str(node.get("id") or "") or None
    return "deal", None


def _deduplicate_candidates(candidates: list[CandidateInput]) -> list[CandidateInput]:
    seen = set()
    result = []
    for candidate in sorted(candidates, key=lambda item: -item.confidence):
        key = (
            candidate.canonical_key,
            candidate.scope_type,
            candidate.scope_id,
            json.dumps(candidate.value, sort_keys=True, default=str),
            candidate.source_node_id,
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    return result


async def _persist_and_validate_candidates(
    session,
    *,
    document,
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
        candidate = DocumentCandidateFactRow(
            tenant_id=document.tenant_id,
            workspace_id=document.workspace_id,
            deal_id=document.deal_id,
            deal_document_id=document.id,
            interpretation_run_id=run.id,
            canonical_key=item.canonical_key,
            scope_type=item.scope_type,
            scope_id=item.scope_id,
            value=item.value,
            display_value=item.display_value,
            data_type=item.data_type,
            unit=item.unit,
            currency=item.currency,
            effective_date=item.effective_date or document.effective_date,
            period=item.period,
            definition=item.definition,
            extraction_method=item.extraction_method,
            confidence=item.confidence,
            alternatives=item.alternatives,
        )
        findings = _candidate_findings(item, node=node, spec=spec)
        if item.effective_date and item.effective_date != document.effective_date:
            source_quotes = [
                item.quoted_text,
                *(quote for _node_id, quote in item.additional_sources),
            ]
            quoted_dates = {
                _parse_date(match.group(0))
                for quote in source_quotes
                for match in re.finditer(_value_pattern("date"), quote)
            }
            if item.effective_date not in quoted_dates:
                findings.append({"code": "semantic_effective_date_unresolved", "severity": "blocking",
                                 "detail": "The proposed effective date is not established by this document or quotation."})
        if canonical.status != "complete":
            findings.append(
                {
                    "code": "document_quality_requires_review",
                    "severity": "blocking",
                    "detail": (
                        "The source document has unresolved, truncated, or "
                        "low-confidence pages and cannot admit authoritative facts."
                    ),
                }
            )
        existing_fields = list((await session.scalars(
            select(ExtractedFieldRow)
            .where(
                ExtractedFieldRow.deal_id == document.deal_id,
                ExtractedFieldRow.canonical_key == item.canonical_key,
                ExtractedFieldRow.scope_type == item.scope_type,
                ExtractedFieldRow.scope_id == item.scope_id,
            )
        )).all())
        current = next(
            (
                field for field in existing_fields
                if _candidate_overlaps_field(item, field)
            ),
            None,
        )
        if current is not None and not _values_equal(current.value, item.value):
            findings.append(
                {
                    "code": "authoritative_value_conflict",
                    "severity": "blocking",
                    "detail": "Candidate conflicts with current authoritative Deal evidence.",
                    "current_field_id": current.id,
                }
            )
        if spec.requires_professional_review:
            findings.append(
                {
                    "code": "professional_interpretation_required",
                    "severity": "blocking",
                    "detail": "The evidence contract reserves this term for professional review.",
                }
            )
        candidate.validation_findings = findings
        candidate.validation_status = "requires_review" if findings else "passed"
        candidate.admission_status = "needs_review" if findings else "candidate"
        session.add(candidate)
        await session.flush()
        sources: list[DocumentCandidateFactSourceRow] = []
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
                _block_candidate(candidate, {
                    "code": "supporting_source_not_resolved",
                    "severity": "blocking",
                    "detail": "A supporting source node is unavailable.",
                })
                continue
            normalized_node = " ".join(str(source_node.get("text") or "").split())
            normalized_quote = " ".join(str(quoted_text or "").split())
            if not normalized_quote or normalized_quote not in normalized_node:
                _block_candidate(candidate, {
                    "code": "supporting_source_quote_not_resolved",
                    "severity": "blocking",
                    "detail": "Supporting evidence does not resolve inside its cited node.",
                })
                continue
            locator = dict(source_node.get("locator") or {})
            source = DocumentCandidateFactSourceRow(
                tenant_id=document.tenant_id,
                workspace_id=document.workspace_id,
                deal_id=document.deal_id,
                candidate_fact_id=candidate.id,
                deal_document_id=document.id,
                canonical_node_id=source_node_id,
                page_number=locator.get("page"),
                sheet_name=locator.get("sheet"),
                table_name=(f"table:{locator['table']}" if locator.get("table") is not None else None),
                row_label=(str(locator.get("row")) if locator.get("row") is not None else None),
                column_label=locator.get("column_label"),
                cell_range=locator.get("cell_range"),
                bounding_box=({"coordinates": locator.get("bounding_box")} if locator.get("bounding_box") else None),
                source_locator=locator,
                quoted_text=quoted_text,
                source_hash=str(source_node.get("source_hash") or ""),
            )
            session.add(source)
            sources.append(source)
        persisted.append((candidate, sources, spec))
    await session.flush()
    return persisted


def _candidate_findings(
    item: CandidateInput,
    *,
    node: dict[str, Any],
    spec: EvidenceFieldSpec,
) -> list[dict[str, Any]]:
    findings = list(item.validation_findings)
    if item.scope_type == "unresolved_subject":
        findings.append({"code": "semantic_subject_ambiguous", "severity": "blocking",
                         "detail": "Several source subjects match; segment and resolve the evidence before admission."})
    node_text = " ".join(str(node.get("text") or "").casefold().split())
    quote = " ".join(item.quoted_text.casefold().split())
    if not quote or quote not in node_text:
        findings.append(
            {
                "code": "source_quote_not_resolved",
                "severity": "blocking",
                "detail": "Quoted evidence does not resolve inside the cited canonical node.",
            }
        )
    # Verify the field/value relationship, not merely quotation membership.
    if not spec.requires_professional_review:
        if item.extraction_method.startswith("deterministic_lease_"):
            from cyrenza.cre.lease_economics import validate_lease_observation

            established, source_currency = validate_lease_observation(
                canonical_key=item.canonical_key,
                value=item.value,
                quoted_text=item.quoted_text,
            )
        else:
            matched = _find_labeled_value(item.quoted_text, spec)
            established, _, source_currency = _coerce_value(matched[0], spec) if matched else (None, None, None)
        if node.get("kind") == "table_cell":
            header = str((node.get("locator") or {}).get("column_label") or "")
            if any(_text_similarity(header, alias) >= _SEMANTIC_HEADER_THRESHOLD for alias in spec.aliases):
                established, _, source_currency = _coerce_value(node.get("text"), spec)
        if established is None or not _values_equal(established, item.value):
            findings.append({
                "code": "semantic_field_not_established", "severity": "blocking",
                "detail": "The cited field label, value, and evidence contract do not establish the same fact.",
            })
        if item.currency and source_currency and item.currency != source_currency:
            findings.append({"code": "semantic_currency_mismatch", "severity": "blocking",
                             "detail": "Candidate currency disagrees with its cited field."})
        if spec.unit and item.unit != spec.unit:
            findings.append({"code": "semantic_unit_mismatch", "severity": "blocking",
                             "detail": "Candidate unit disagrees with the evidence contract."})
    minimum = _MODEL_ADMISSION_CONFIDENCE if item.extraction_method == "model_contract" else _ADMISSION_CONFIDENCE
    if item.confidence < minimum:
        findings.append(
            {
                "code": "confidence_below_admission_threshold",
                "severity": "blocking",
                "detail": f"Candidate confidence is below {minimum:.2f}.",
            }
        )
    if item.data_type != spec.data_type:
        findings.append(
            {
                "code": "contract_data_type_mismatch",
                "severity": "blocking",
                "detail": f"Expected {spec.data_type}; received {item.data_type}.",
            }
        )
    if item.value is None or item.value == "":
        findings.append(
            {
                "code": "candidate_value_missing",
                "severity": "blocking",
                "detail": "Candidate has no typed value.",
            }
        )
    findings.extend(_candidate_period_findings(item))
    attributes = dict(node.get("attributes") or {})
    source_confidence = attributes.get("confidence")
    if source_confidence is not None and float(source_confidence) < 0.82:
        findings.append(
            {
                "code": "ocr_region_confidence_below_admission_threshold",
                "severity": "blocking",
                "detail": "The cited OCR region is below the evidence-admission threshold.",
            }
        )
    if attributes.get("source_resolution") == "page_only":
        findings.append(
            {
                "code": "ocr_page_only_source_requires_review",
                "severity": "blocking",
                "detail": ("Vision OCR recovered page text without exact line or cell coordinates."),
            }
        )
    if attributes.get("review_required"):
        findings.append(
            {
                "code": "non_controlling_source_context_requires_review",
                "severity": "blocking",
                "detail": ("The cited source is a comment, note, or other non-controlling document context."),
            }
        )
    if attributes.get("text_truncated"):
        findings.append(
            {
                "code": "source_node_text_is_truncated",
                "severity": "blocking",
                "detail": "The cited source node was not recovered in full.",
            }
        )
    return findings


def _candidate_exception_route(
    candidates: list[DocumentCandidateFactRow],
) -> str:
    """Route candidate blocks without turning product defects into review work."""
    codes = {
        str(finding.get("code") or "") for candidate in candidates for finding in (candidate.validation_findings or [])
    }
    if codes and codes <= _PROFESSIONAL_JUDGMENT_FINDINGS:
        return "professional_judgment"
    return "system_production"


def _candidate_period_bounds(candidate) -> tuple[date | None, date | None]:
    period = dict(getattr(candidate, "period", None) or {})
    if not period:
        return None, None
    return (
        _parse_date(str(period.get("start_date") or "")),
        _parse_date(str(period.get("end_date") or "")),
    )


def _candidate_period_findings(item: CandidateInput) -> list[dict[str, Any]]:
    period = dict(item.period or {})
    if not period:
        return []
    start, end = _candidate_period_bounds(item)
    if start is None or end is None or start > end:
        return [{
            "code": "candidate_period_invalid",
            "severity": "blocking",
            "detail": "The evidence period is missing, reversed, or not a valid date range.",
        }]
    if item.effective_date is not None and item.effective_date != start:
        return [{
            "code": "candidate_period_effective_date_mismatch",
            "severity": "blocking",
            "detail": "The candidate effective date does not equal its evidence-period start.",
        }]
    quotes = [
        item.quoted_text,
        *(quote for _node_id, quote in item.additional_sources),
    ]
    quoted_dates = {
        parsed
        for quote in quotes
        for match in re.finditer(_value_pattern("date"), quote)
        if (parsed := _parse_date(match.group(0))) is not None
    }
    if start not in quoted_dates:
        return [{
            "code": "candidate_period_start_not_established",
            "severity": "blocking",
            "detail": "The evidence does not establish the proposed period start.",
        }]
    if period.get("end_date_derivation") == "day_before_next_period":
        next_start = _parse_date(str(period.get("next_period_start") or ""))
        if next_start is None or next_start not in quoted_dates or end != next_start - timedelta(days=1):
            return [{
                "code": "candidate_period_end_derivation_invalid",
                "severity": "blocking",
                "detail": "The initial rent period end is not established by the next scheduled period.",
            }]
    elif end not in quoted_dates:
        return [{
            "code": "candidate_period_end_not_established",
            "severity": "blocking",
            "detail": "The evidence does not establish the proposed period end.",
        }]
    return []


def _date_ranges_overlap(
    left_start: date | None,
    left_end: date | None,
    right_start: date | None,
    right_end: date | None,
) -> bool:
    minimum = date.min
    maximum = date.max
    return max(left_start or minimum, right_start or minimum) <= min(
        left_end or maximum,
        right_end or maximum,
    )


def _candidate_rows_overlap(left, right) -> bool:
    left_start, left_end = _candidate_period_bounds(left)
    right_start, right_end = _candidate_period_bounds(right)
    if left_start is None and left_end is None:
        return True
    if right_start is None and right_end is None:
        return True
    return _date_ranges_overlap(left_start, left_end, right_start, right_end)


def _candidate_overlaps_field(candidate: CandidateInput, field: ExtractedFieldRow) -> bool:
    start, end = _candidate_period_bounds(candidate)
    if start is None and end is None:
        return bool(field.is_current)
    return _date_ranges_overlap(start, end, field.effective_date, field.valid_to)


def _apply_cross_candidate_checks(persisted) -> None:
    by_scope: dict[tuple[str, str | None], dict[str, DocumentCandidateFactRow]] = {}
    competing: dict[tuple[str, str | None, str], list[DocumentCandidateFactRow]] = {}
    for candidate, _source, _spec in persisted:
        competing.setdefault((candidate.scope_type, candidate.scope_id, candidate.canonical_key), []).append(candidate)
        by_scope.setdefault((candidate.scope_type, candidate.scope_id), {})[candidate.canonical_key] = candidate
    for candidates in competing.values():
        if any(
            not _values_equal(left.value, right.value)
            and _candidate_rows_overlap(left, right)
            for index, left in enumerate(candidates)
            for right in candidates[index + 1:]
        ):
            for candidate in candidates:
                _block_candidate(candidate, {
                    "code": "conflicting_values_in_subject", "severity": "blocking",
                    "detail": "Several values describe the same field and subject; resolve period, definition or authority before admission.",
                })
    for values in by_scope.values():
        monthly = values.get("lease.base_rent_monthly")
        annual = values.get("lease.base_rent_annual")
        if monthly and annual:
            expected = Decimal(str(monthly.value)) * Decimal("12")
            actual = Decimal(str(annual.value))
            tolerance = max(Decimal("1"), abs(actual) * Decimal("0.005"))
            if abs(expected - actual) > tolerance:
                finding = {
                    "code": "monthly_annual_rent_mismatch",
                    "severity": "blocking",
                    "detail": "Monthly and annual rent do not reconcile within 0.5%.",
                }
                for candidate in (monthly, annual):
                    _block_candidate(candidate, finding)
        _check_date_order(
            values,
            "lease.commencement_date",
            "lease.expiration_date",
            "lease_term_date_order_invalid",
        )
        _check_date_order(
            values,
            "insurance.effective_date",
            "insurance.expiration_date",
            "insurance_period_date_order_invalid",
        )
        _check_date_order(
            values,
            "transaction.execution_date",
            "transaction.closing_date",
            "transaction_date_order_invalid",
        )
        _check_arithmetic_identity(
            values,
            left="financials.total_assets",
            adjustment="financials.total_liabilities",
            result="financials.net_worth",
            subtract=True,
            code="borrower_balance_sheet_does_not_reconcile",
        )
        _check_arithmetic_identity(
            values,
            left="budget.original",
            adjustment="budget.approved_changes",
            result="budget.revised",
            subtract=False,
            code="revised_budget_does_not_reconcile",
        )
        requested = values.get("draw.requested")
        approved = values.get("draw.approved")
        funded = values.get("draw.funded")
        if requested and approved and _decimal(approved.value) > _decimal(requested.value):
            finding = {
                "code": "draw_approval_exceeds_request",
                "severity": "blocking",
                "detail": "Approved draw exceeds the requested amount.",
            }
            for candidate in (requested, approved):
                _block_candidate(candidate, finding)
        if approved and funded and _decimal(funded.value) > _decimal(approved.value):
            finding = {
                "code": "draw_funding_exceeds_approval",
                "severity": "blocking",
                "detail": "Funded draw exceeds the approved amount.",
            }
            for candidate in (approved, funded):
                _block_candidate(candidate, finding)
        for key, candidate in values.items():
            if key in _BOUNDED_PERCENTAGE_KEYS:
                number = _decimal(candidate.value)
                if number < 0 or number > 1:
                    _block_candidate(
                        candidate,
                        {
                            "code": "percentage_outside_valid_range",
                            "severity": "blocking",
                            "detail": f"{key} must be between 0 and 100%.",
                        },
                    )
            if key in _STRICTLY_POSITIVE_KEYS and _decimal(candidate.value) <= 0:
                _block_candidate(
                    candidate,
                    {
                        "code": "value_must_be_positive",
                        "severity": "blocking",
                        "detail": f"{key} must be greater than zero.",
                    },
                )


_BOUNDED_PERCENTAGE_KEYS = frozenset(
    {
        "property.occupancy",
        "transaction.stated_cap_rate",
        "valuation.cap_rate",
        "loan.interest_rate",
        "loan.revised_rate",
        "loan.max_ltv",
        "loan.min_debt_yield",
        "bid.recovery_rate",
        "workout.recovery_rate",
        "workout.loss_severity",
    }
)
_STRICTLY_POSITIVE_KEYS = frozenset(
    {
        "transaction.asking_price",
        "transaction.purchase_price",
        "valuation.market_value",
        "valuation.stabilized_value",
        "loan.original_amount",
        "loan.current_balance",
        "loan.amount",
        "property.rentable_area",
        "lease.rentable_area",
        "loan.min_dscr",
    }
)


def _block_candidate(
    candidate: DocumentCandidateFactRow,
    finding: dict[str, Any],
) -> None:
    candidate.validation_status = "requires_review"
    candidate.admission_status = "needs_review"
    existing = list(candidate.validation_findings or [])
    if not any(item.get("code") == finding.get("code") for item in existing):
        candidate.validation_findings = [*existing, finding]


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def _check_date_order(
    values: dict[str, DocumentCandidateFactRow],
    earlier_key: str,
    later_key: str,
    code: str,
) -> None:
    earlier = values.get(earlier_key)
    later = values.get(later_key)
    if not earlier or not later:
        return
    earlier_date = _parse_date(str(earlier.value))
    later_date = _parse_date(str(later.value))
    if earlier_date is None or later_date is None or earlier_date <= later_date:
        return
    finding = {
        "code": code,
        "severity": "blocking",
        "detail": f"{earlier_key} occurs after {later_key}.",
    }
    _block_candidate(earlier, finding)
    _block_candidate(later, finding)


def _check_arithmetic_identity(
    values: dict[str, DocumentCandidateFactRow],
    *,
    left: str,
    adjustment: str,
    result: str,
    subtract: bool,
    code: str,
) -> None:
    left_candidate = values.get(left)
    adjustment_candidate = values.get(adjustment)
    result_candidate = values.get(result)
    if left_candidate is None or adjustment_candidate is None or result_candidate is None:
        return
    left_value = _decimal(left_candidate.value)
    adjustment_value = _decimal(adjustment_candidate.value)
    result_value = _decimal(result_candidate.value)
    expected = left_value - adjustment_value if subtract else left_value + adjustment_value
    tolerance = max(Decimal("1"), abs(result_value) * Decimal("0.005"))
    if abs(expected - result_value) <= tolerance:
        return
    finding = {
        "code": code,
        "severity": "blocking",
        "detail": f"{left}, {adjustment}, and {result} do not reconcile.",
    }
    for candidate in (
        left_candidate,
        adjustment_candidate,
        result_candidate,
    ):
        _block_candidate(candidate, finding)


async def _admit_candidate(
    session,
    *,
    candidate: DocumentCandidateFactRow,
    sources: list[DocumentCandidateFactSourceRow],
    spec: EvidenceFieldSpec,
    human_approved: bool = False,
) -> bool:
    if not sources:
        return False
    if spec.requires_professional_review and not human_approved:
        return False
    field: ExtractedFieldRow | None = None
    period_start, period_end = _candidate_period_bounds(candidate)
    if period_start is not None or period_end is not None:
        existing_fields = list((await session.scalars(
            select(ExtractedFieldRow).where(
                ExtractedFieldRow.deal_id == candidate.deal_id,
                ExtractedFieldRow.canonical_key == candidate.canonical_key,
                ExtractedFieldRow.scope_type == candidate.scope_type,
                ExtractedFieldRow.scope_id == candidate.scope_id,
            )
        )).all())
        overlapping = [
            field for field in existing_fields
            if _date_ranges_overlap(
                period_start,
                period_end,
                field.effective_date,
                field.valid_to,
            )
        ]
        field = next(
            (
                row for row in overlapping
                if row.effective_date == period_start
                and row.valid_to == period_end
                and _values_equal(row.value, candidate.value)
            ),
            None,
        )
        if field is None and overlapping:
            return False
        if field is None:
            today = datetime.now(UTC).date()
            field = ExtractedFieldRow(
                tenant_id=candidate.tenant_id,
                deal_id=candidate.deal_id,
                canonical_key=candidate.canonical_key,
                scope_type=candidate.scope_type,
                scope_id=candidate.scope_id,
                value=candidate.value,
                display_value=candidate.display_value,
                data_type=candidate.data_type,
                unit=candidate.unit,
                currency=candidate.currency,
                confidence=candidate.confidence,
                extraction_method=candidate.extraction_method,
                review_status=("approved" if human_approved else "system_validated"),
                effective_date=period_start,
                valid_to=period_end,
                is_current=(
                    (period_start is None or period_start <= today)
                    and (period_end is None or today <= period_end)
                ),
            )
            session.add(field)
            await session.flush()
        await _attach_admitted_field_sources(
            session,
            candidate=candidate,
            field=field,
            sources=sources,
        )
        candidate.admission_status = "admitted"
        candidate.admitted_field_id = field.id
        return True
    current = await session.scalar(
        select(ExtractedFieldRow)
        .where(
            ExtractedFieldRow.deal_id == candidate.deal_id,
            ExtractedFieldRow.canonical_key == candidate.canonical_key,
            ExtractedFieldRow.scope_type == candidate.scope_type,
            ExtractedFieldRow.scope_id == candidate.scope_id,
            ExtractedFieldRow.is_current.is_(True),
        )
        .limit(1)
    )
    superseded_field_id = None
    if current is not None:
        if not _values_equal(current.value, candidate.value):
            if not human_approved:
                return False
            source_document_ids = select(
                ExtractedFieldSourceRow.deal_document_id,
            ).where(ExtractedFieldSourceRow.extracted_field_id == current.id)
            authority = await session.scalar(
                select(DealDocumentRelationshipRow)
                .where(
                    DealDocumentRelationshipRow.tenant_id == candidate.tenant_id,
                    DealDocumentRelationshipRow.deal_id == candidate.deal_id,
                    DealDocumentRelationshipRow.from_document_id == candidate.deal_document_id,
                    DealDocumentRelationshipRow.to_document_id.in_(source_document_ids),
                    DealDocumentRelationshipRow.relationship_type.in_(
                        {
                            "amends",
                            "supersedes",
                            "restates",
                        }
                    ),
                    DealDocumentRelationshipRow.status == "confirmed",
                    DealDocumentRelationshipRow.confirmed_by_user_id.is_not(None),
                    DealDocumentRelationshipRow.confirmed_at.is_not(None),
                    DealDocumentRelationshipRow.effective_date.is_not(None),
                )
                .limit(1)
            )
            if authority is None:
                return False
            effective_date = candidate.effective_date or authority.effective_date
            if effective_date is None or effective_date < authority.effective_date:
                return False
            if current.effective_date and effective_date < current.effective_date:
                return False
            candidate.effective_date = effective_date
            current.is_current = effective_date > datetime.now(UTC).date()
            superseded_field_id = current.id
            current = None
        else:
            field = current
    if current is None:
        field = ExtractedFieldRow(
            tenant_id=candidate.tenant_id,
            deal_id=candidate.deal_id,
            canonical_key=candidate.canonical_key,
            scope_type=candidate.scope_type,
            scope_id=candidate.scope_id,
            value=candidate.value,
            display_value=candidate.display_value,
            data_type=candidate.data_type,
            unit=candidate.unit,
            currency=candidate.currency,
            confidence=candidate.confidence,
            extraction_method=candidate.extraction_method,
            review_status=("approved" if human_approved else "system_validated"),
            effective_date=candidate.effective_date,
            supersedes_field_id=superseded_field_id,
            is_current=(candidate.effective_date is None or candidate.effective_date <= datetime.now(UTC).date()),
        )
        session.add(field)
        await session.flush()
    if field is None:
        return False
    await _attach_admitted_field_sources(
        session,
        candidate=candidate,
        field=field,
        sources=sources,
    )
    candidate.admission_status = "admitted"
    candidate.admitted_field_id = field.id
    return True


async def _attach_admitted_field_sources(
    session,
    *,
    candidate: DocumentCandidateFactRow,
    field: ExtractedFieldRow,
    sources: list[DocumentCandidateFactSourceRow],
) -> None:
    for source in sources:
        existing_source = await session.scalar(
            select(ExtractedFieldSourceRow.id)
            .where(
                ExtractedFieldSourceRow.extracted_field_id == field.id,
                ExtractedFieldSourceRow.deal_document_id == candidate.deal_document_id,
                ExtractedFieldSourceRow.source_hash == source.source_hash,
            )
            .limit(1)
        )
        if existing_source is not None:
            continue
        session.add(ExtractedFieldSourceRow(
            tenant_id=candidate.tenant_id,
            deal_id=candidate.deal_id,
            extracted_field_id=field.id,
            deal_document_id=candidate.deal_document_id,
            page_number=source.page_number,
            sheet_name=source.sheet_name,
            table_name=source.table_name,
            row_label=source.row_label,
            column_label=source.column_label,
            cell_range=source.cell_range,
            bounding_box=source.bounding_box,
            source_locator=source.source_locator or {},
            quoted_text=source.quoted_text,
            source_hash=source.source_hash,
        ))


async def infer_document_relationships(
    session,
    *,
    document: DealDocumentRow,
    contract: EvidenceContract,
    candidates: list[DocumentCandidateFactRow],
) -> RelationshipInferenceResult:
    target_kinds: set[str] = set()
    relationship_type = "relates_to"
    if document.document_kind == "lease_amendment":
        target_kinds = {"lease", "lease_amendment"}
        relationship_type = "amends"
    elif document.document_kind == "modification_proposal":
        target_kinds = {"loan_agreement", "modification_proposal"}
        relationship_type = "proposes_modification_to"
    elif document.document_kind in {"default_notice", "covenant_compliance"}:
        target_kinds = {"loan_agreement"}
    elif document.document_kind in _VERSION_SENSITIVE_KINDS:
        target_kinds = {document.document_kind}
        relationship_type = (
            "restates"
            if document.document_kind
            in {
                "construction_budget",
                "development_programme",
                "capital_plan",
            }
            else "supersedes"
        )
    if not target_kinds:
        return RelationshipInferenceResult(())
    possible = list(
        (
            await session.scalars(
                select(DealDocumentRow)
                .where(
                    DealDocumentRow.deal_id == document.deal_id,
                    DealDocumentRow.id != document.id,
                    DealDocumentRow.document_kind.in_(target_kinds),
                )
                .order_by(
                    DealDocumentRow.effective_date.desc(),
                    DealDocumentRow.as_of_date.desc(),
                    DealDocumentRow.created_at.desc(),
                )
            )
        ).all()
    )
    if not possible:
        return RelationshipInferenceResult(())
    subject_keys = _relationship_subject_keys(document.document_kind)
    current_subject = _subject_values(candidates, subject_keys)
    possible_ids = [row.id for row in possible]
    possible_candidates = (
        list(
            (
                await session.scalars(
                    select(DocumentCandidateFactRow).where(
                        DocumentCandidateFactRow.deal_document_id.in_(possible_ids),
                        DocumentCandidateFactRow.canonical_key.in_(subject_keys),
                    )
                )
            ).all()
        )
        if subject_keys
        else []
    )
    by_document: dict[str, list[DocumentCandidateFactRow]] = {}
    for candidate in possible_candidates:
        by_document.setdefault(candidate.deal_document_id, []).append(candidate)
    alternatives = []
    for possible_document in possible:
        target_subject = _subject_values(
            by_document.get(possible_document.id, []),
            subject_keys,
        )
        matched_keys = sorted(key for key, values in current_subject.items() if values & target_subject.get(key, set()))
        alternatives.append(
            {
                "document_id": possible_document.id,
                "document_kind": possible_document.document_kind,
                "matched_subject_keys": matched_keys,
                "subject_match_score": len(matched_keys),
                "effective_date": (
                    possible_document.effective_date.isoformat() if possible_document.effective_date else None
                ),
                "as_of_date": (possible_document.as_of_date.isoformat() if possible_document.as_of_date else None),
            }
        )
    if len(possible) == 1:
        target = possible[0]
    else:
        ranked = sorted(
            alternatives,
            key=lambda item: -int(item["subject_match_score"]),
        )
        best_score = int(ranked[0]["subject_match_score"])
        next_score = int(ranked[1]["subject_match_score"])
        if best_score == 0 or best_score == next_score:
            return RelationshipInferenceResult(
                (),
                ambiguous=True,
                alternatives=tuple(alternatives),
            )
        target = next(row for row in possible if row.id == ranked[0]["document_id"])
    existing = await session.scalar(
        select(DealDocumentRelationshipRow).where(
            DealDocumentRelationshipRow.from_document_id == document.id,
            DealDocumentRelationshipRow.to_document_id == target.id,
            DealDocumentRelationshipRow.relationship_type == relationship_type,
        )
    )
    if existing is not None:
        return RelationshipInferenceResult(
            (existing,),
            alternatives=tuple(alternatives),
        )
    target_alternative = next(item for item in alternatives if item["document_id"] == target.id)
    matched_subject_keys = list(target_alternative["matched_subject_keys"])
    row = DealDocumentRelationshipRow(
        tenant_id=document.tenant_id,
        workspace_id=document.workspace_id,
        deal_id=document.deal_id,
        from_document_id=document.id,
        to_document_id=target.id,
        relationship_type=relationship_type,
        status="proposed",
        effective_date=document.effective_date or document.as_of_date or next((
            _parse_date(str(candidate.value)) for candidate in candidates
            if candidate.canonical_key in {"amendment.execution_date", "document.as_of_date"}
            and candidate.validation_status == "passed"
        ), None),
        confidence=(0.94 if matched_subject_keys else 0.90),
        evidence=[
            {"candidate_fact_id": candidate.id, "canonical_key": candidate.canonical_key}
            for candidate in candidates
            if candidate.effective_date is not None
        ][:20],
        rationale=(
            f"{document.document_kind} is related to {target.document_kind}"
            + (
                " through matching " + ", ".join(matched_subject_keys)
                if matched_subject_keys
                else " as the only eligible Deal document"
            )
            + ". Confirmation is required before authority changes."
        ),
    )
    session.add(row)
    await session.flush()
    return RelationshipInferenceResult(
        (row,),
        alternatives=tuple(alternatives),
    )


def _relationship_subject_keys(document_kind: str) -> set[str]:
    if document_kind == "lease_amendment":
        return {
            "lease.tenant_name",
            "lease.suite",
            "lease.premises",
            "property.name",
            "property.address",
        }
    if document_kind in {
        "modification_proposal",
        "default_notice",
        "covenant_compliance",
        "loan_statement",
        "loan_agreement",
    }:
        return {
            "loan.borrower",
            "loan.lender",
            "loan.account_number",
            "property.name",
            "property.address",
        }
    return {
        "property.name",
        "property.address",
        "property.parcel_id",
        "document.as_of_date",
    }


def _subject_values(
    candidates: list[DocumentCandidateFactRow],
    keys: set[str],
) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for candidate in candidates:
        if candidate.canonical_key not in keys:
            continue
        values = candidate.value if isinstance(candidate.value, list) else [candidate.value]
        normalized = {_normalize(str(value)) for value in values if _normalize(str(value))}
        if normalized:
            result.setdefault(candidate.canonical_key, set()).update(normalized)
    return result


async def decide_document_relationship(
    session,
    *,
    relationship: DealDocumentRelationshipRow,
    decision: str,
    user_id: str,
) -> DealDocumentRelationshipRow:
    if decision not in {"confirmed", "rejected"}:
        raise ValueError("Relationship decision must be confirmed or rejected")
    relationship.status = decision
    relationship.confirmed_by_user_id = user_id
    relationship.confirmed_at = datetime.now(UTC)
    if decision == "confirmed" and relationship.relationship_type in {
        "amends",
        "supersedes",
        "restates",
    }:
        newer_document = await session.get(
            DealDocumentRow,
            relationship.from_document_id,
        )
        older_document = await session.get(
            DealDocumentRow,
            relationship.to_document_id,
        )
        if (
            relationship.relationship_type in {"supersedes", "restates"}
            and relationship.effective_date is not None
            and relationship.effective_date <= datetime.now(UTC).date()
        ):
            if newer_document is not None:
                newer_document.is_primary = True
            if older_document is not None:
                older_document.is_primary = False
        # Confirming document identity is not approving every field in it.
        # Field admission owns explicit supersedes_field_id chains. In
        # particular, a rent amendment must not retire a whole LeaseRecord
        # and discard unchanged expiry, options, or notice obligations.
    await session.flush()
    return relationship


async def review_candidate_fact(
    session,
    *,
    candidate: DocumentCandidateFactRow,
    decision: str,
    user_id: str,
) -> DocumentCandidateFactRow:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Candidate decision must be approved or rejected")
    if decision == "rejected":
        candidate.reviewed_by_user_id = user_id
        candidate.reviewed_at = datetime.now(UTC)
        candidate.admission_status = "rejected"
        return candidate
    sources = list((await session.scalars(
        select(DocumentCandidateFactSourceRow)
        .where(
            DocumentCandidateFactSourceRow.candidate_fact_id == candidate.id,
        )
    )).all())
    if not sources:
        raise ValueError("Candidate has no resolved source")
    # Customer authority may resolve reserved judgment, never a system defect.
    unresolved = [
        finding
        for finding in candidate.validation_findings or []
        if finding.get("code") not in _PROFESSIONAL_JUDGMENT_FINDINGS
    ]
    if unresolved:
        raise ValueError("Candidate has unresolved system-production failures; customer approval cannot override them")
    run = await session.get(
        DealDocumentInterpretationRunRow,
        candidate.interpretation_run_id,
    )
    if run is None or not run.evidence_contract_kind:
        raise ValueError("Candidate interpretation run no longer exists")
    spec = evidence_contract(run.evidence_contract_kind).field(candidate.canonical_key)
    if spec is None:
        raise ValueError("Candidate key is outside the evidence contract")
    admitted = await _admit_candidate(
        session,
        candidate=candidate,
        sources=sources,
        spec=spec,
        human_approved=True,
    )
    if not admitted:
        raise ValueError("Candidate still requires a confirmed controlling-document relationship or corrected evidence")
    candidate.validation_status = "passed"
    candidate.validation_findings = []
    candidate.reviewed_by_user_id = user_id
    candidate.reviewed_at = datetime.now(UTC)
    remaining = await session.scalar(
        select(DocumentCandidateFactRow.id)
        .where(
            DocumentCandidateFactRow.interpretation_run_id == candidate.interpretation_run_id,
            DocumentCandidateFactRow.id != candidate.id,
            DocumentCandidateFactRow.admission_status == "needs_review",
        )
        .limit(1)
    )
    if remaining is None:
        exception = await session.scalar(
            select(DealProductionExceptionRow).where(
                DealProductionExceptionRow.deal_document_id == candidate.deal_document_id,
                DealProductionExceptionRow.exception_key == "interpretation:candidate_review",
                DealProductionExceptionRow.status == "open",
            )
        )
        if exception is not None:
            exception.status = "resolved"
            exception.resolution = "All interpretation candidates were reviewed."
            exception.resolved_by_user_id = user_id
            exception.resolved_at = datetime.now(UTC)
            await session.flush()
            await _sync_one_exception_to_authority_work(
                session,
                run_id=candidate.interpretation_run_id,
                exception=exception,
            )
    return candidate


async def _sync_interpretation_exceptions(
    session,
    *,
    document: DealDocumentRow,
    run: DealDocumentInterpretationRunRow,
    generated: dict[str, dict[str, Any]],
) -> None:
    existing = list(
        (
            await session.scalars(
                select(DealProductionExceptionRow).where(
                    DealProductionExceptionRow.deal_document_id == document.id,
                    DealProductionExceptionRow.exception_key.like("interpretation:%"),
                )
            )
        ).all()
    )
    by_key = {row.exception_key: row for row in existing}
    now = datetime.now(UTC)
    for key, payload in generated.items():
        payload = {
            **payload,
            "context": {
                **dict(payload.get("context") or {}),
                "interpretation_run_id": run.id,
            },
        }
        row = by_key.get(key)
        if row is None:
            row = DealProductionExceptionRow(
                tenant_id=document.tenant_id,
                workspace_id=document.workspace_id,
                deal_id=document.deal_id,
                deal_document_id=document.id,
                exception_key=key,
                table_name="document_interpretation",
                **payload,
            )
            session.add(row)
        else:
            for field_name, value in payload.items():
                setattr(row, field_name, value)
        row.status = "open"
        row.resolution = None
        row.resolved_at = None
    for key, row in by_key.items():
        if key not in generated and row.status == "open":
            row.status = "resolved"
            row.resolution = "Automatically resolved by a complete interpretation run."
            row.resolved_at = now
    await session.flush()
    current = list((await session.scalars(
        select(DealProductionExceptionRow).where(
            DealProductionExceptionRow.deal_document_id == document.id,
            DealProductionExceptionRow.exception_key.like("interpretation:%"),
        )
    )).all())
    for exception in current:
        await _sync_one_exception_to_authority_work(
            session, run_id=run.id, exception=exception,
        )


async def _sync_one_exception_to_authority_work(
    session,
    *,
    run_id: str,
    exception: DealProductionExceptionRow,
) -> None:
    """Project component failure into every Work record that depends on it."""

    from cyrenza.cre.work_authority import upsert_work_exception

    links = list((await session.scalars(
        select(ProfessionalWorkComponentRow).where(
            ProfessionalWorkComponentRow.document_interpretation_run_id == run_id,
        )
    )).all())
    for link in links:
        work = await session.get(ProfessionalWorkRow, link.professional_work_id)
        if work is None:
            continue
        await upsert_work_exception(
            session,
            work=work,
            exception_key=(
                f"document:{exception.deal_document_id}:{exception.exception_key}"
            ),
            category=exception.category,
            responsibility=exception.route,
            severity=exception.severity,
            blocking=exception.severity in {"critical", "high", "medium"},
            title=exception.title,
            detail=exception.detail,
            context={
                **dict(exception.context or {}),
                "deal_document_id": exception.deal_document_id,
                "interpretation_run_id": run_id,
            },
            assigned_user_id=exception.assigned_user_id,
            source_exception_id=exception.id,
            status="resolved" if exception.status == "resolved" else "open",
            resolution=exception.resolution,
            resolved_by_user_id=exception.resolved_by_user_id,
            resolved_at=exception.resolved_at,
        )


def _values_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float, Decimal)) and isinstance(right, (int, float, Decimal)):
        left_number, right_number = Decimal(str(left)), Decimal(str(right))
        return left_number.is_finite() and right_number.is_finite() and left_number == right_number
    return json.dumps(left, sort_keys=True, default=str) == json.dumps(
        right,
        sort_keys=True,
        default=str,
    )


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9%]+", " ", value.lower()).strip()


__all__ = [
    "CandidateInput",
    "InterpretationResult",
    "decide_document_relationship",
    "infer_document_relationships",
    "interpret_deal_document",
    "review_candidate_fact",
]
