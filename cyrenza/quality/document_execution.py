"""Execute adjudicated CRE documents through the production interpretation path.

Readiness is an observed property of running code against exact source bytes.
This module deliberately creates ordinary Deal, Vault and interpretation rows
in an isolated database and calls ``interpret_deal_document``.  It does not
reimplement extraction or infer observations from ground truth.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.cre.document_interpretation import interpret_deal_document
from cyrenza.cre.document_structure import (
    REPRESENTATION_VERSION,
    _requires_high_fidelity_retry,
    _select_extraction,
)
from cyrenza.db import Base
from cyrenza.models import (
    DealDocumentInterpretationRunRow,
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealRow,
    DocumentCandidateFactRow,
    DocumentCandidateFactSourceRow,
    PropertyRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.quality.document_readiness import (
    DocumentReadinessReport,
    evaluate_document_cases,
    validate_document_cases,
)
from cyrenza.vault.parser_boundary import extract_quality_bytes_isolated
from cyrenza.vault.storage import EXTENSION_TO_TYPE

EXECUTION_PIPELINE_VERSION = "document-production-v1"


@dataclass(frozen=True)
class DocumentCorpusExecution:
    report: DocumentReadinessReport
    cases: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "document-readiness-results-v1",
            "report": self.report.to_dict(),
            "cases": list(self.cases),
        }


async def execute_document_corpus(
    manifest_path: Path,
    *,
    allow_model: bool = False,
) -> DocumentCorpusExecution:
    """Run every sourced case through parser, classifier and Deal admission.

    Cases without ``source_document.path`` are rejected.  The source hash is
    checked before parsing, and any prewritten ``observed`` value is replaced
    with database state produced by this run.
    """
    manifest_path = manifest_path.resolve()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "document-readiness-v1":
        raise ValueError("Unsupported document-intelligence corpus schema")
    cases = copy.deepcopy(list(payload.get("cases") or []))
    validate_document_cases(cases, require_sources=True)

    # The isolated database makes the corpus replayable without mutating a
    # customer tenant or relying on an existing PostgreSQL installation.
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        await _seed_execution_identity(session_factory)
        groups: dict[str, tuple[str, str]] = {}
        documents: dict[str, str] = {}
        document_kinds: dict[str, str] = {}

        for position, case in enumerate(cases, start=1):
            source_path = _source_path(manifest_path, case)
            raw_bytes = await asyncio.to_thread(source_path.read_bytes)
            source_hash = hashlib.sha256(raw_bytes).hexdigest()
            declared_hash = str(case["source_document"].get("sha256") or "")
            if source_hash != declared_hash:
                raise ValueError(
                    f"Corpus source hash mismatch for {case['id']}: "
                    f"expected {declared_hash}, observed {source_hash}"
                )
            document_type = _document_type(source_path, case)
            extraction = await extract_quality_bytes_isolated(
                raw_bytes, document_type,
            )
            if (
                document_type in {"pdf", "image"}
                and _requires_high_fidelity_retry(extraction)
            ):
                retry = await extract_quality_bytes_isolated(
                    raw_bytes, document_type, strategy="hi_fi",
                )
                extraction = _select_extraction(extraction, retry)

            group_key = str(case.get("deal_group") or case["id"])
            property_id, deal_id = await _ensure_deal_group(
                session_factory,
                groups=groups,
                group_key=group_key,
                case=case,
            )
            document_id = await _seed_source_document(
                session_factory,
                position=position,
                case=case,
                source_path=source_path,
                source_hash=source_hash,
                document_type=document_type,
                property_id=property_id,
                deal_id=deal_id,
            )
            documents[str(case["id"])] = document_id
            document_kinds[document_id] = str(case["document_kind"])

            result = await interpret_deal_document(
                document_id,
                session_factory=session_factory,
                extraction=extraction,
                allow_model=allow_model,
            )
            case["observed"] = await _observed_result(
                session_factory,
                document_id=document_id,
                run_id=result.run_id,
                source_hash=source_hash,
                allow_model=allow_model,
                document_kinds=document_kinds,
            )

        # Relationships can only be proposed when an earlier document in the
        # same Deal exists. Refresh all observations after the complete group
        # has run so both hierarchy and field metrics reflect durable state.
        for case in cases:
            document_id = documents[str(case["id"])]
            execution = dict(case["observed"]["execution"])
            case["observed"] = await _observed_result(
                session_factory,
                document_id=document_id,
                run_id=str(execution["interpretation_run_id"]),
                source_hash=str(execution["source_sha256"]),
                allow_model=allow_model,
                document_kinds=document_kinds,
            )

        report = evaluate_document_cases(cases)
        return DocumentCorpusExecution(report=report, cases=tuple(cases))
    finally:
        await engine.dispose()


async def _seed_execution_identity(session_factory) -> None:
    async with session_factory() as session:
        tenant = TenantRow(
            id="corpus-tenant", name="Document Corpus", slug="document-corpus",
        )
        user = UserRow(
            id="corpus-user",
            tenant_id=tenant.id,
            email="document-corpus@cyrenza.invalid",
            username="document-corpus",
        )
        workspace = WorkspaceRow(
            id="corpus-workspace",
            tenant_id=tenant.id,
            name="Document Corpus",
            slug="document-corpus",
            owner_id=user.id,
        )
        session.add_all([tenant, user, workspace])
        await session.commit()


async def _ensure_deal_group(
    session_factory,
    *,
    groups: dict[str, tuple[str, str]],
    group_key: str,
    case: dict[str, Any],
) -> tuple[str, str]:
    current = groups.get(group_key)
    if current is not None:
        async with session_factory() as session:
            property_row = await session.get(PropertyRow, current[0])
            deal = await session.get(DealRow, current[1])
            if (
                property_row is None
                or deal is None
                or property_row.asset_class != case["asset_class"]
                or deal.deal_type != case["deal_type"]
            ):
                raise ValueError(
                    f"Corpus Deal group {group_key!r} mixes domain axes"
                )
        return current

    property_id = str(uuid.uuid4())
    deal_id = str(uuid.uuid4())
    async with session_factory() as session:
        session.add(PropertyRow(
            id=property_id,
            tenant_id="corpus-tenant",
            workspace_id="corpus-workspace",
            name=f"Corpus property: {group_key}",
            asset_class=case["asset_class"],
            currency=str(case.get("currency") or "USD"),
            created_by_user_id="corpus-user",
        ))
        session.add(DealRow(
            id=deal_id,
            tenant_id="corpus-tenant",
            workspace_id="corpus-workspace",
            property_id=property_id,
            name=f"Corpus Deal: {group_key}",
            deal_type=case["deal_type"],
            currency=str(case.get("currency") or "USD"),
            created_by_user_id="corpus-user",
        ))
        await session.commit()
    groups[group_key] = (property_id, deal_id)
    return property_id, deal_id


async def _seed_source_document(
    session_factory,
    *,
    position: int,
    case: dict[str, Any],
    source_path: Path,
    source_hash: str,
    document_type: str,
    property_id: str,
    deal_id: str,
) -> str:
    del property_id  # Property ownership is carried by the seeded Deal.
    file_id = str(uuid.uuid4())
    document_id = str(uuid.uuid4())
    effective_date = _optional_date(case.get("effective_date"))
    async with session_factory() as session:
        session.add(VaultFileRow(
            id=file_id,
            tenant_id="corpus-tenant",
            workspace_id="corpus-workspace",
            filename=source_path.name,
            document_type=document_type,
            size_bytes=source_path.stat().st_size,
            storage_path=str(source_path),
            storage_backend="local",
            content_hash=source_hash,
            status="ready",
            security_status="clean",
            owner_id="corpus-user",
        ))
        session.add(DealDocumentRow(
            id=document_id,
            tenant_id="corpus-tenant",
            workspace_id="corpus-workspace",
            deal_id=deal_id,
            vault_file_id=file_id,
            document_kind=case["document_kind"],
            effective_date=effective_date,
            linked_by_user_id="corpus-user",
            metadata_={"corpus_case_id": case["id"], "sequence": position},
        ))
        await session.commit()
    return document_id


async def _observed_result(
    session_factory,
    *,
    document_id: str,
    run_id: str,
    source_hash: str,
    allow_model: bool,
    document_kinds: dict[str, str],
) -> dict[str, Any]:
    async with session_factory() as session:
        run = await session.get(DealDocumentInterpretationRunRow, run_id)
        if run is None:
            raise RuntimeError("Corpus interpretation did not create a durable run")
        candidates = list((await session.scalars(
            select(DocumentCandidateFactRow).where(
                DocumentCandidateFactRow.interpretation_run_id == run_id,
            ).order_by(DocumentCandidateFactRow.created_at, DocumentCandidateFactRow.id)
        )).all())
        candidate_ids = [candidate.id for candidate in candidates]
        sources = list((await session.scalars(
            select(DocumentCandidateFactSourceRow).where(
                DocumentCandidateFactSourceRow.candidate_fact_id.in_(candidate_ids),
            )
        )).all()) if candidate_ids else []
        sources_by_candidate: dict[str, list[DocumentCandidateFactSourceRow]] = {}
        for source in sources:
            sources_by_candidate.setdefault(source.candidate_fact_id, []).append(source)
        exceptions = list((await session.scalars(
            select(DealProductionExceptionRow).where(
                DealProductionExceptionRow.deal_document_id == document_id,
                DealProductionExceptionRow.status == "open",
            ).order_by(DealProductionExceptionRow.exception_key)
        )).all())
        relationships = list((await session.scalars(
            select(DealDocumentRelationshipRow).where(
                DealDocumentRelationshipRow.from_document_id == document_id,
            ).order_by(DealDocumentRelationshipRow.created_at)
        )).all())

        observed_candidates = []
        for candidate in candidates:
            source = _primary_observation_source(
                candidate,
                sources_by_candidate.get(candidate.id, []),
            )
            observed_candidates.append({
                "canonical_key": candidate.canonical_key,
                "value": candidate.value,
                "source_node_id": (
                    source.canonical_node_id if source is not None else None
                ),
                "admitted": candidate.admission_status == "admitted",
                "requires_review": candidate.validation_status == "requires_review",
                "extraction_method": candidate.extraction_method,
                "validation_findings": list(candidate.validation_findings or []),
            })
        observed: dict[str, Any] = {
            "document_kind": run.predicted_document_kind,
            "classification_requires_confirmation": (
                run.classification_requires_confirmation
            ),
            "candidates": observed_candidates,
            "exceptions": [exception.category for exception in exceptions],
            "review_minutes": None,
            "execution": {
                "pipeline_version": EXECUTION_PIPELINE_VERSION,
                "representation_version": REPRESENTATION_VERSION,
                "source_sha256": source_hash,
                "interpretation_run_id": run.id,
                "outcome": run.outcome,
                "model_assistance_enabled": allow_model,
                "classification_confidence": run.classification_confidence,
                "evidence_contract_kind": run.evidence_contract_kind,
                "evidence_contract_version": run.evidence_contract_version,
                "metrics": dict(run.metrics or {}),
            },
        }
        if relationships:
            relationship = relationships[0]
            observed["relationship"] = {
                "relationship_type": relationship.relationship_type,
                "target_document_kind": document_kinds.get(
                    relationship.to_document_id,
                ),
            }
        return observed


def _primary_observation_source(candidate, sources):
    """Choose the source that actually establishes the candidate value.

    A deterministic rent-period candidate can retain supporting term and
    adjacent-period nodes. Database row order is not professional provenance;
    re-derive the primary source from the field/value relationship.
    """
    if candidate.extraction_method.startswith("deterministic_lease_"):
        from cyrenza.cre.lease_economics import validate_lease_observation

        for source in sources:
            value, _currency = validate_lease_observation(
                canonical_key=candidate.canonical_key,
                value=candidate.value,
                quoted_text=source.quoted_text or "",
            )
            if _observation_values_equal(value, candidate.value):
                return source
    return min(sources, key=lambda source: source.id) if sources else None


def _observation_values_equal(left, right) -> bool:
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) == float(right)
    return left == right


def _source_path(manifest_path: Path, case: dict[str, Any]) -> Path:
    raw_path = str(case["source_document"].get("path") or "").strip()
    if not raw_path:
        raise ValueError(f"Corpus case {case['id']} has no source_document.path")
    path = Path(raw_path)
    if not path.is_absolute():
        path = manifest_path.parent / path
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"Corpus source does not exist for {case['id']}: {path}")
    return path


def _document_type(source_path: Path, case: dict[str, Any]) -> str:
    declared = str(case["source_document"].get("document_type") or "").strip()
    if declared:
        return declared
    try:
        return EXTENSION_TO_TYPE[source_path.suffix.lower()]
    except KeyError as exc:
        raise ValueError(
            f"Corpus source type is unknown for {case['id']}: {source_path.suffix}"
        ) from exc


def _optional_date(value: Any) -> date | None:
    if value in {None, ""}:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"Invalid corpus effective_date: {value}") from exc


__all__ = [
    "DocumentCorpusExecution",
    "EXECUTION_PIPELINE_VERSION",
    "execute_document_corpus",
]
