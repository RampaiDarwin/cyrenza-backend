"""Recheck preserved evidence through the existing domain authorization guards.

Conversation ownership is not a permanent grant to its source material. A
restricted basis hides the whole conversation: prose and titles can disclose
as much as a citation. Stored history is never deleted or rewritten here.
"""
from __future__ import annotations

import json
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.app_utils import require_workspace_member
from cyrenza.models import (
    ApiKeyRow,
    ArtifactProvenanceRow,
    ArtifactRow,
    ConversationRow,
    MessageRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.tabular_access import require_tabular_access
from cyrenza.vault.acl import authorized_vault_files

logger = structlog.get_logger(__name__)


def evidence_references(value: Any):
    """Read explicit identity fields, never infer resources from quoted prose."""
    if isinstance(value, list):
        for item in value:
            yield from evidence_references(item)
    elif isinstance(value, dict):
        for reference in value.get("_authorization_references") or []:
            if isinstance(reference, (list, tuple)) and len(reference) == 2 and all(isinstance(part, str) for part in reference):
                yield tuple(reference)
        for key in ("vault_file_id", "source_file_id", "file_id"):
            if isinstance(value.get(key), str) and value[key]:
                yield "vault", value[key]
        if isinstance(value.get("deal_document_id"), str) and value["deal_document_id"]:
            yield "deal_document", value["deal_document_id"]
        for file_id in value.get("vault_file_ids", []) or []:
            if isinstance(file_id, str):
                yield "vault", file_id
        kind = value.get("source_type")
        source_id = value.get("source_id")
        if kind in {"rag", "vault_rag", "vault", "vault_file"} and value.get("document_id"):
            yield "vault", value["document_id"]
        if kind in {"vault", "vault_file"} and isinstance(source_id, str) and not any(value.get(key) for key in ("vault_file_id", "source_file_id", "file_id", "document_id")):
            yield "vault", source_id.split(":", 1)[0]
        elif kind in {"rag", "vault_rag"} and not value.get("document_id"):
            # Historical chunk-only receipts cannot re-establish a file grant.
            yield "unresolved_evidence", str(source_id or "")
        elif kind in {"artifact", "deal", "tabular", "collection"} and isinstance(source_id, str):
            yield kind, source_id
        elif kind == "deal_projection" and isinstance(source_id, str):
            yield "deal", source_id
        if value.get("kind") in {"vault_file", "deal", "tabular", "artifact"} and isinstance(value.get("id"), str):
            yield "vault" if value["kind"] == "vault_file" else value["kind"], value["id"]
        for key in ("artifact_id", "tabular_id", "deal_id", "collection_id"):
            if isinstance(value.get(key), str) and value[key]:
                yield key.removesuffix("_id"), value[key]
        if isinstance(value.get("valuation_run_id"), str) and value["valuation_run_id"]:
            yield "valuation", value["valuation_run_id"]
        for item in value.values():
            if isinstance(item, (dict, list)):
                yield from evidence_references(item)
        raw_result = value.get("result_content")
        if isinstance(raw_result, str):
            try:
                decoded = json.loads(raw_result)
            except (ValueError, RecursionError):
                decoded = None
            if isinstance(decoded, (dict, list)):
                yield from evidence_references(decoded)


async def visible_artifacts(rows, *, auth, session):
    visible = []
    checked: set[tuple[str, str]] = set()
    for row in rows:
        try:
            await require_artifact_evidence_access(artifact_id=row.id, auth=auth, session=session, checked=checked)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            continue
        visible.append(row)
    return visible


async def require_material_access(*, references, auth, session, checked=None, visiting=None):
    checked = checked if checked is not None else set()
    references = set(references)
    for kind, identifier in sorted(references):
        if kind != "collection" or (kind, identifier) in checked:
            continue
        from cyrenza.collections import collection_files, require_collection

        collection = await require_collection(identifier, auth=auth, session=session)
        _, unavailable = await collection_files(collection=collection, auth=auth, session=session)
        if unavailable:
            raise HTTPException(404, "Result not available")
        checked.add((kind, identifier))
    document_ids = {identifier for kind, identifier in references if kind == "deal_document" and (kind, identifier) not in checked}
    if document_ids:
        from cyrenza.models import DealDocumentRow

        documents = (await session.scalars(select(DealDocumentRow).where(
            DealDocumentRow.tenant_id == auth.tenant_id, DealDocumentRow.id.in_(document_ids),
        ))).all()
        if {row.id for row in documents} != document_ids:
            raise HTTPException(404, "Result not available")
        for document in documents:
            references.update({("vault", document.vault_file_id), ("deal", document.deal_id)})
        references.difference_update(("deal_document", identifier) for identifier in document_ids)
    file_ids = {identifier for kind, identifier in references if kind == "vault" and (kind, identifier) not in checked}
    if file_ids:
        scopes = (await session.execute(select(VaultFileRow.id, VaultFileRow.workspace_id).where(
            VaultFileRow.tenant_id == auth.tenant_id, VaultFileRow.id.in_(file_ids),
        ))).all()
        if {row.id for row in scopes} != file_ids:
            raise HTTPException(404, "Result not available")
        by_workspace: dict[str, list[str]] = {}
        for row in scopes:
            by_workspace.setdefault(row.workspace_id, []).append(row.id)
        for workspace_id, requested in by_workspace.items():
            allowed = await authorized_vault_files(tenant_id=auth.tenant_id, user_id=auth.user_id, workspace_id=workspace_id, requested_ids=requested, db=session, latest_only=False, include_pending=True, tenant_role=auth.role)
            if {row.id for row in allowed} != set(requested):
                raise HTTPException(404, "Result not available")
        checked.update(("vault", identifier) for identifier in file_ids)
    for kind, identifier in references:
        if (kind, identifier) in checked:
            continue
        if kind == "deal":
            await require_deal_access(deal_id=identifier, auth=auth, session=session, allow_shared_read=True)
        elif kind == "tabular":
            await require_tabular_access(tabular_id=identifier, auth=auth, session=session)
        elif kind == "artifact":
            await require_artifact_evidence_access(artifact_id=identifier, auth=auth, session=session, checked=checked, visiting=visiting)
        elif kind == "valuation":
            from cyrenza.models import DealValuationRunRow

            run = await session.get(DealValuationRunRow, identifier)
            if run is None or run.tenant_id != auth.tenant_id:
                raise HTTPException(404, "Valuation not available")
            await require_analysis_evidence_access(run=run, auth=auth, session=session)
        else:
            raise HTTPException(404, "Result not available")
        checked.add((kind, identifier))
    checked.update(("deal_document", identifier) for identifier in document_ids)


async def require_analysis_evidence_access(*, run, auth, session):
    """Saved economics retain the access boundary of their source basis."""
    from cyrenza.cre.work_authority import (
        WorkAuthorityNotFoundError,
        WorkEvidenceAccessError,
        get_authorized_work,
    )

    if run.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Analysis not found")
    await require_workspace_member(run.workspace_id, auth, session, min_role="viewer")
    references = set(evidence_references(run.source_snapshot or {}))
    references.update(evidence_references(getattr(run, "market_evidence", []) or []))
    if run.deal_id:
        references.add(("deal", run.deal_id))
    if getattr(run, "model_artifact_id", None):
        references.add(("artifact", run.model_artifact_id))
    try:
        if run.professional_work_id:
            work = await get_authorized_work(session, work_id=run.professional_work_id,
                tenant_id=auth.tenant_id, user_id=auth.user_id, caller_role=auth.role)
            if work.workspace_id != run.workspace_id:
                raise HTTPException(404, "Analysis not found")
        await require_material_access(references=references, auth=auth, session=session)
    except (WorkAuthorityNotFoundError, WorkEvidenceAccessError) as exc:
        raise HTTPException(404, "Analysis not found") from exc
    except HTTPException as exc:
        if exc.status_code not in {403, 404, 409}:
            raise
        raise HTTPException(404, "Analysis not found") from exc
    return run


async def require_decision_evidence_access(*, package, auth, session):
    """Decision material cannot launder a restricted analysis or work product."""
    from cyrenza.models import (
        DealDocumentRow,
        DealProductionDeliverableRow,
        DealUnderwritingRunRow,
    )

    if package.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Decision material not found")
    await require_workspace_member(package.workspace_id, auth, session, min_role="viewer")
    references = {("deal", package.deal_id)}
    if package.underwriting_run_id:
        run = await session.get(DealUnderwritingRunRow, package.underwriting_run_id)
        if run is None or run.deal_id != package.deal_id or run.workspace_id != package.workspace_id:
            raise HTTPException(404, "Decision material not found")
        await require_analysis_evidence_access(run=run, auth=auth, session=session)
        references.update(evidence_references(run.source_snapshot or {}))
        if run.model_artifact_id:
            references.add(("artifact", run.model_artifact_id))
    for field in ("memo_artifact_id", "underwriting_memo_artifact_id"):
        identifier = getattr(package, field, None)
        if identifier:
            references.add(("artifact", identifier))
    document_ids = set(package.supporting_deal_document_ids or [])
    if document_ids:
        documents = list((await session.scalars(select(DealDocumentRow).where(
            DealDocumentRow.tenant_id == auth.tenant_id, DealDocumentRow.deal_id == package.deal_id,
            DealDocumentRow.workspace_id == package.workspace_id, DealDocumentRow.id.in_(document_ids),
        ))).all())
        if {row.id for row in documents} != document_ids:
            raise HTTPException(404, "Decision material not found")
        references.update(("vault", row.vault_file_id) for row in documents)
    deliverable_ids = set(package.supporting_deliverable_ids or [])
    for identifier in deliverable_ids:
        deliverable = await session.get(DealProductionDeliverableRow, identifier)
        if (deliverable is None or deliverable.tenant_id != auth.tenant_id
                or deliverable.workspace_id != package.workspace_id or deliverable.deal_id != package.deal_id):
            raise HTTPException(404, "Decision material not found")
        references.update(await require_deliverable_evidence_access(deliverable=deliverable, auth=auth, session=session))
    await require_material_access(references=references, auth=auth, session=session)
    return references


async def require_deliverable_evidence_access(*, deliverable, auth, session):
    """A produced document's history and review inherit its exact source access."""
    from cyrenza.cre.work_authority import WorkAuthorityNotFoundError, WorkEvidenceAccessError, get_authorized_work
    from cyrenza.models import ProductionDeliverableVersionRow

    if deliverable.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Produced work not found")
    await require_workspace_member(deliverable.workspace_id, auth, session, min_role="viewer")
    try:
        work = await get_authorized_work(session, work_id=deliverable.professional_work_id,
            tenant_id=auth.tenant_id, user_id=auth.user_id, caller_role=auth.role)
    except (WorkAuthorityNotFoundError, WorkEvidenceAccessError) as exc:
        raise HTTPException(404, "Produced work not found") from exc
    if work.workspace_id != deliverable.workspace_id:
        raise HTTPException(404, "Produced work not found")
    references = set()
    if deliverable.deal_id:
        references.add(("deal", deliverable.deal_id))
    versions = (await session.scalars(select(ProductionDeliverableVersionRow).where(
        ProductionDeliverableVersionRow.tenant_id == auth.tenant_id,
        ProductionDeliverableVersionRow.deliverable_id == deliverable.id,
    ))).all()
    for version in versions:
        references.update(evidence_references(version.source_snapshot))
        references.update(evidence_references(version.output_snapshot))
        if version.artifact_id:
            references.add(("artifact", version.artifact_id))
    await require_material_access(references=references, auth=auth, session=session)
    return references


async def require_conversation_evidence_access(*, conversation, auth, session, checked=None):
    if conversation.tenant_id != auth.tenant_id or conversation.user_id != auth.user_id:
        raise HTTPException(404, "Conversation not found")
    await require_workspace_member(conversation.workspace_id, auth, session, min_role="viewer")
    if conversation.collection_id:
        from cyrenza.collections import require_collection

        await require_collection(conversation.collection_id, auth=auth, session=session,
                                 workspace_id=conversation.workspace_id)
    references = set()
    if conversation.deal_id:
        references.add(("deal", conversation.deal_id))
    # Focus itself is not the evidence basis. An obsolete table focus may be
    # cleared; persisted source receipts/results must still be authorized.
    rows = (await session.scalars(select(MessageRow).where(MessageRow.tenant_id == auth.tenant_id, MessageRow.conversation_id == conversation.id))).all()
    for row in rows:
        # Display manifests contain labels/counts, not source identities.
        references.update(evidence_references((row.metadata_ or {}).get("context_receipt")))
        references.update(evidence_references(row.attachments))
        references.update(evidence_references(row.citations))
        references.update(evidence_references(row.tool_calls))
    try:
        await require_material_access(references=references, auth=auth, session=session, checked=checked)
    except HTTPException as exc:
        if exc.status_code not in {403, 404, 409}:
            raise
        raise HTTPException(404, "Conversation not found") from exc
    return references


async def require_artifact_evidence_access(*, artifact_id, auth, session, checked=None, visiting=None):
    artifact = await session.get(ArtifactRow, artifact_id)
    if artifact is None or artifact.tenant_id != auth.tenant_id or artifact.deleted_at:
        raise HTTPException(404, "Artifact not found")
    workspace_id = artifact.workspace_id
    if not workspace_id and artifact.conversation_id:
        conversation = await session.get(ConversationRow, artifact.conversation_id)
        workspace_id = conversation.workspace_id if conversation and conversation.tenant_id == auth.tenant_id else None
    if not workspace_id:
        raise HTTPException(404, "Artifact not found")
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    if artifact.conversation_id:
        conversation = await session.get(ConversationRow, artifact.conversation_id)
        if conversation is None or conversation.tenant_id != auth.tenant_id:
            raise HTTPException(404, "Artifact not found")
        if conversation.collection_id:
            from cyrenza.collections import require_collection

            try:
                await require_collection(conversation.collection_id, auth=auth, session=session,
                                         workspace_id=workspace_id)
            except HTTPException as exc:
                if exc.status_code not in {403, 404, 409}:
                    raise
                raise HTTPException(404, "Artifact not found") from exc
    checked = checked if checked is not None else set()
    visiting = visiting if visiting is not None else set()
    if artifact_id in visiting:
        raise HTTPException(404, "Artifact not found")
    visiting.add(artifact_id)
    sources = (await session.scalars(select(ArtifactProvenanceRow).where(ArtifactProvenanceRow.tenant_id == auth.tenant_id, ArtifactProvenanceRow.artifact_id == artifact_id))).all()
    references = {("vault", row.source_file_id) for row in sources if row.source_file_id}
    references.update(evidence_references(artifact.metadata_))
    references.discard(("artifact", artifact_id))
    if artifact.deal_id:
        references.add(("deal", artifact.deal_id))
    try:
        await require_material_access(references=references, auth=auth, session=session, checked=checked, visiting=visiting)
    except HTTPException as exc:
        checked.discard(("artifact", artifact_id))
        if exc.status_code not in {403, 404, 409}:
            raise
        raise HTTPException(404, "Artifact not found") from exc
    finally:
        visiting.discard(artifact_id)
    checked.add(("artifact", artifact_id))
    return artifact


async def guard_stream_output(
    inner, *, auth, session_factory, stream_id: str,
    conversation_id: str | None = None, workspace_id: str | None = None,
    references=None, read_snapshot: bool = True,
    resource_path: str = "/v1/chat/completions",
):
    """Reauthorize before each emitted data frame, using a fresh short read.

    Only evidence identities are retained; access decisions and ORM identities
    are never cached across frames. The read transaction closes before yield
    or provider wait. Bytes already delivered cannot be recalled. A revocation
    committed after a check can race that one frame; subsequent frames recheck.
    """
    from cyrenza.db import bind_tenant_to_session
    from cyrenza.pipeline.sse_accumulator import _parse_sse_frame, sse_frame
    from cyrenza.pipeline.stream_persistence import fetch_snapshot

    # The live public projection adds identities from full private tool
    # results into this same set before emitting any related result frame.
    material = references if references is not None else set()
    history_loaded = False
    async with aclosing(inner):
        async for frame in inner:
            parsed = _parse_sse_frame(frame)
            if parsed is None and frame == b"event: ping\ndata: {}\n\n":
                # Resume keepalives intentionally have no event ID so they
                # cannot advance the replay cursor.
                parsed = ("ping", "", "{}")
            if parsed is None:
                continue
            event_type, _, encoded = parsed
            try:
                data = json.loads(encoded)
            except (ValueError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            stream_id = stream_id or str(data.get("stream_id") or "")
            if event_type == "message_start":
                conversation_id = (data.get("message") or {}).get("conversation_id") or conversation_id
            material.update(evidence_references(data.get("presentation")))
            material.update(evidence_references(data.get("document")))
            material.update(evidence_references(data.get("artifact")))
            failure = None
            try:
                async with session_factory() as reader:
                    await bind_tenant_to_session(reader, auth.tenant_id)
                    user = await reader.get(UserRow, auth.user_id)
                    tenant = await reader.get(TenantRow, auth.tenant_id)
                    if user is None or user.tenant_id != auth.tenant_id or user.status != "active" or tenant is None or not tenant.is_active:
                        raise HTTPException(403, "Access unavailable")
                    # Service keys never inherit a later privilege elevation
                    # of their creator; their request authority stays scoped.
                    current_auth = replace(auth, role=user.role if auth.principal_type != "service" else "user")
                    if auth.credential_id:
                        key = await reader.get(ApiKeyRow, auth.credential_id)
                        expires = key.expires_at if key else None
                        if expires and expires.tzinfo is None:
                            expires = expires.replace(tzinfo=UTC)
                        if key is None or key.user_id != auth.user_id or key.tenant_id != auth.tenant_id or key.revoked_at or (expires and expires <= datetime.now(UTC)):
                            raise HTTPException(403, "Access unavailable")
                        from cyrenza.security.api_key_authorization import authorize_api_key_request

                        authorize_api_key_request(scopes=key.scopes, method="GET", path=resource_path)
                        if set(auth.scopes or []) - set(key.scopes or []):
                            raise HTTPException(403, "Access unavailable")
                    if conversation_id:
                        conv = await reader.get(ConversationRow, conversation_id)
                        if conv is None or conv.tenant_id != auth.tenant_id or conv.user_id != auth.user_id or conv.status != "active":
                            raise HTTPException(403, "Access unavailable")
                        if workspace_id and conv.workspace_id != workspace_id:
                            raise HTTPException(403, "Access unavailable")
                        workspace_id = conv.workspace_id
                        if conv.deal_id:
                            material.add(("deal", conv.deal_id))
                        if not history_loaded:
                            material.update(await require_conversation_evidence_access(conversation=conv, auth=current_auth, session=reader))
                            history_loaded = True
                        if read_snapshot:
                            snapshot = await fetch_snapshot(session=reader, stream_id=stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id)
                            if snapshot:
                                material.update(evidence_references(snapshot.get("tool_calls")))
                    if workspace_id:
                        workspace = await reader.get(WorkspaceRow, workspace_id)
                        if workspace is None or not workspace.is_active:
                            raise HTTPException(403, "Access unavailable")
                        await require_workspace_member(workspace_id, current_auth, reader, min_role="viewer")
                    await require_material_access(references=material, auth=current_auth, session=reader)
            except HTTPException as exc:
                if exc.status_code in {401, 403, 404, 409}:
                    failure = ("ACCESS_REVOKED", "Access to this response is no longer available.", False)
                else:
                    failure = ("ACCESS_CHECK_FAILED", "Access could not be verified. The response has stopped safely.", True)
            # rationale: any authorization infrastructure failure must stop
            # delivery; the public response must not contain its diagnostics.
            except Exception:
                failure = ("ACCESS_CHECK_FAILED", "Access could not be verified. The response has stopped safely.", True)
            if failure:
                code, message, recoverable = failure
                logger.warning("stream_access_stopped", stream_id=stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id, code=code)
                yield sse_frame("stream_error", "", json.dumps({"stream_id": stream_id, "error_code": code, "error_message": message, "recoverable": recoverable, "partial_content": False}))
                yield sse_frame("message_stop", "", json.dumps({"stream_id": stream_id, "stop_reason": "error"}))
                return
            yield frame
