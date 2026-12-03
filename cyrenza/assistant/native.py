"""Authorized native context and compare-before-write on existing work.

These are client-supplied snapshots and client read-back receipts, NOT provider
attestation, Office SSO or a second production engine. A document tag identifies
a candidate association; current actor, conversation, evidence and result checks
still authorize every use. No client-supplied script or replacement content is
accepted as an Assistant-produced edit.
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select

from cyrenza.assistant.instructions import instruction_for_actor
from cyrenza.assistant.office_identity import resolve_office_actor
from cyrenza.models import ConversationRow, NativeContextReference, NativeContextRow, NativeEditRow, VaultFileRow
from cyrenza.pipeline.stream_execution import owned_stream_session
from cyrenza.security.derived_access import require_conversation_evidence_access

Scalar = str | int | float | bool | None


class NativeText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["text"] = "text"
    text: str = Field(max_length=100_000)

    @field_validator("text")
    @classmethod
    def normalized_line_endings(cls, value):
        return value.replace("\r\n", "\n").replace("\r", "\n")


class NativeGrid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["grid"] = "grid"
    values: list[list[Scalar]] = Field(min_length=1, max_length=1000)
    formulas: list[list[str]] | None = None

    @model_validator(mode="after")
    def bounded_rectangle(self):
        width = len(self.values[0])
        if not 1 <= width <= 100 or len(self.values) * width > 20_000 or any(len(row) != width for row in self.values):
            raise ValueError("A bounded rectangular range is required")
        if any(isinstance(value, float) and not math.isfinite(value) for row in self.values for value in row):
            raise ValueError("Native numbers must be finite")
        if any(isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) > 2**53 - 1 for row in self.values for value in row):
            raise ValueError("Native numbers must fit the client's safe numeric range")
        # JSON/Office numbers do not distinguish 125000 from 125000.0.
        # Normalize that representational difference before hashing/read-back.
        self.values = [[int(value) if type(value) is float and value.is_integer() else value for value in row]
            for row in self.values]
        if any(isinstance(value, str) and len(value) > 10_000 for row in self.values for value in row):
            raise ValueError("Native cell text exceeds the capture limit")
        if self.formulas is None:
            self.formulas = [[""] * width for _ in self.values]
        if len(self.formulas) != len(self.values) or any(len(row) != width for row in self.formulas):
            raise ValueError("Formula observations must match the captured range")
        if any(len(value) > 10_000 for row in self.formulas for value in row):
            raise ValueError("Native formula text exceeds the capture limit")
        return self


NativeContent = Annotated[NativeText | NativeGrid, Field(discriminator="kind")]
CaptureState = Literal["empty", "processing", "ready", "failed", "rejected"]


class NativeActorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connector_id: str = Field(min_length=1, max_length=36)
    object_id: str = Field(min_length=1, max_length=1500)
    target_id: str = Field(min_length=1, max_length=255)

    @field_validator("object_id", "target_id")
    @classmethod
    def exact_identifier(cls, value):
        if value != value.strip() or any(ord(char) < 32 for char in value):
            raise ValueError("Native identifiers must be exact bounded references")
        return value


class NativeResultRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["tabular", "artifact"]
    id: str = Field(min_length=1, max_length=36)


class NativeBindIn(NativeActorIn):
    host: Literal["outlook", "excel", "word"]
    conversation_id: str | None = Field(default=None, max_length=36)
    result: NativeResultRef | None = None


class NativeCaptureIn(NativeActorIn):
    expected_revision: int = Field(ge=0)
    external_version: str = Field(min_length=1, max_length=255)
    content: NativeContent


class NativePlanIn(NativeActorIn):
    expected_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=100)
    result: NativeResultRef


class NativeBeginIn(NativeCaptureIn):
    pass


class NativeReadbackIn(NativeActorIn):
    expected_revision: int = Field(ge=1)
    external_version: str = Field(min_length=1, max_length=255)
    content: NativeContent


class NativeCorrectionIn(NativeActorIn):
    """Explicit human intent; replacement values come only from screened capture."""
    expected_revision: int = Field(ge=1)
    applied_edit_id: str = Field(min_length=1, max_length=36)
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def meaningful_reason(cls, value):
        if not value.strip():
            raise ValueError("A professional correction reason is required")
        return value.strip()


class NativeCorrectionOut(BaseModel):
    context_id: str
    tabular_id: str
    capture_file_id: str
    capture_revision: int
    changed_cell_ids: list[str]
    basis: Literal["professional_input"] = "professional_input"


class NativeContextOut(BaseModel):
    id: str
    host: Literal["outlook", "excel", "word"]
    conversation_id: str
    workspace_id: str
    revision: int
    state: CaptureState
    capture_file_id: str | None
    content_hash: str | None
    external_version: str | None
    result: NativeResultRef | None
    capture_authority: Literal["authenticated_client_snapshot"] = "authenticated_client_snapshot"


class NativeEditOut(BaseModel):
    id: str
    context_id: str
    state: Literal["planned", "applying", "applied", "conflict", "uncertain", "outdated"]
    base_revision: int
    after_hash: str
    operation: dict | None = None
    # Receipt is an authenticated client report, not independently verified
    # Microsoft application or cloud-save acknowledgement.
    verification: Literal["not_observed", "client_readback_matched", "client_readback_conflict"]


def content_bytes(content) -> bytes:
    raw = json.dumps(content.model_dump(mode="json"), sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > 250_000:
        raise HTTPException(413, "Native capture exceeds the snapshot limit")
    return raw


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _object_hash(host, object_id, identity):
    return _hash([host, identity.account_id, object_id])


async def _context(session, *, identifier, body, auth):
    actor, identity = await resolve_office_actor(auth=auth, session=session, connector_id=body.connector_id)
    row = await session.scalar(select(NativeContextRow).where(NativeContextRow.id == identifier)
        .with_for_update().execution_options(populate_existing=True))
    if row is None or row.tenant_id != actor.tenant_id or row.owner_id != actor.user_id:
        raise HTTPException(404, "Native work association not found")
    if row.object_key_hash != _object_hash(row.host, body.object_id, identity) or row.target_id != body.target_id:
        raise HTTPException(409, "This open object does not match the saved work; copied tags do not select context")
    pin = (row.metadata_ or {}).get("identity") or {}
    if pin != {"connector_id": body.connector_id, "account_id": identity.account_id, "address": identity.address}:
        raise HTTPException(403, "The linked native identity changed")
    request = await instruction_for_actor(message="", auth=actor, session=session, conversation_id=row.conversation_id)
    if request.workspace_id != row.workspace_id:
        raise HTTPException(404, "Native work account is unavailable")
    conversation = await session.get(ConversationRow, row.conversation_id, populate_existing=True)
    await require_conversation_evidence_access(conversation=conversation, auth=actor, session=session)
    if row.result_id:
        await _result(session, actor, row, NativeResultRef(kind=row.result_kind, id=row.result_id), require_current=False)
    return row, actor


async def _ready_capture(session, row, identifier) -> tuple[VaultFileRow, CaptureState]:
    capture = await session.get(VaultFileRow, identifier, populate_existing=True)
    if (not capture or capture.tenant_id != row.tenant_id or capture.workspace_id != row.workspace_id
            or capture.owner_id != row.owner_id or capture.deleted_at is not None):
        raise HTTPException(404, "Native capture is unavailable")
    if capture.status == "rejected" or capture.security_status == "rejected":
        return capture, "rejected"
    if capture.status == "failed" or capture.indexing_status in {"failed", "unsupported"}:
        return capture, "failed"
    if capture.status != "ready" or capture.security_status != "clean" or not capture.is_indexed:
        return capture, "processing"
    if not capture.is_latest:
        raise HTTPException(409, "The captured native content has been superseded")
    return capture, "ready"


async def _projection(session, row):
    pending = (row.metadata_ or {}).get("pending_capture")
    state: CaptureState = "empty"
    if pending:
        capture, state = await _ready_capture(session, row, pending["file_id"])
        if state == "ready":
            row.current_capture_file_id, row.content_hash = capture.id, capture.content_hash
            row.external_version = pending["external_version"]
            row.revision += 1
            row.metadata_ = {key: value for key, value in row.metadata_.items() if key != "pending_capture"}
            await session.commit()
    elif row.current_capture_file_id:
        _, state = await _ready_capture(session, row, row.current_capture_file_id)
    return NativeContextOut(id=row.id, host=row.host, conversation_id=row.conversation_id,
        workspace_id=row.workspace_id, revision=row.revision, state=state, capture_file_id=row.current_capture_file_id,
        content_hash=row.content_hash, external_version=row.external_version,
        result=NativeResultRef(kind=row.result_kind, id=row.result_id) if row.result_id else None)


async def bind_context(*, body: NativeBindIn, auth, session_factory):
    async with session_factory() as read:
        actor, identity = await resolve_office_actor(auth=auth, session=read, connector_id=body.connector_id)
    key = _object_hash(body.host, body.object_id, identity)
    async with owned_stream_session(factory=session_factory, tenant_id=actor.tenant_id,
            stream_id="native-bind:" + _hash([actor.user_id, key, body.target_id])) as session:
        request = await instruction_for_actor(message="", auth=actor, session=session,
            conversation_id=body.conversation_id)
        prior = await session.scalar(select(NativeContextRow).where(NativeContextRow.tenant_id == actor.tenant_id,
            NativeContextRow.owner_id == actor.user_id, NativeContextRow.host == body.host,
            NativeContextRow.object_key_hash == key, NativeContextRow.target_id == body.target_id))
        if prior:
            if body.conversation_id and prior.conversation_id != body.conversation_id:
                raise HTTPException(409, "The native target is already associated with other work")
            if body.result and (prior.result_kind != body.result.kind or prior.result_id != body.result.id):
                raise HTTPException(409, "Native result association differs; preserve the original binding")
            prior, _ = await _context(session, identifier=prior.id, body=body, auth=actor)
            return await _projection(session, prior)
        conversation_id = body.conversation_id or str(uuid.uuid4())
        if not body.conversation_id:
            session.add(ConversationRow(id=conversation_id, tenant_id=actor.tenant_id,
                workspace_id=request.workspace_id, user_id=actor.user_id, title="Assistant instruction"))
            await session.flush()
        row = NativeContextRow(tenant_id=actor.tenant_id, owner_id=actor.user_id,
            workspace_id=request.workspace_id, conversation_id=conversation_id, host=body.host,
            object_key_hash=key, target_id=body.target_id, revision=0,
            metadata_={"identity": {"connector_id": body.connector_id, "account_id": identity.account_id, "address": identity.address}})
        if body.result:
            await _result(session, actor, row, body.result, require_current=False)
            row.result_kind, row.result_id = body.result.kind, body.result.id
        session.add(row)
        await session.commit()
        return await _projection(session, row)


async def inspect_context(*, identifier, body: NativeActorIn, auth, session_factory):
    async with owned_stream_session(factory=session_factory, tenant_id=auth.tenant_id, stream_id="native:" + identifier) as session:
        row, _ = await _context(session, identifier=identifier, body=body, auth=auth)
        return await _projection(session, row)


async def _store_snapshot(session, row, content, *, lineage):
    from cyrenza.vault.ingestion_task import store_and_ingest

    if (row.host == "excel") != isinstance(content, NativeGrid):
        raise HTTPException(422, "The capture shape does not match this host")
    raw = content_bytes(content)
    identifier = await store_and_ingest(filename=f"{row.host}-client-snapshot.json", content_bytes=raw,
        doc_type="json", tenant_id=row.tenant_id, workspace_id=row.workspace_id, user_id=row.owner_id,
        folder=None, session=session, source_lineage=lineage,
        provenance_source="user_upload", firm_knowledge_class="external_reference")
    capture = await session.get(VaultFileRow, identifier, populate_existing=True)
    capture.metadata_ = {**capture.metadata_, "native_capture": {"context_id": row.id,
        "host": row.host, "target_id": row.target_id, "authority": "authenticated_client_snapshot",
        "meaning": "Client-provided content; formulas are observed text, not executed. Not an independently admitted source fact."}}
    await session.commit()
    return capture


async def capture_context(*, identifier, body: NativeCaptureIn, auth, session_factory):
    async with owned_stream_session(factory=session_factory, tenant_id=auth.tenant_id, stream_id="native:" + identifier) as session:
        row, actor = await _context(session, identifier=identifier, body=body, auth=auth)
        before = await _projection(session, row)
        digest = hashlib.sha256(content_bytes(body.content)).hexdigest()
        if before.state == "ready" and row.content_hash == digest and row.external_version == body.external_version:
            return before
        if row.revision != body.expected_revision:
            raise HTTPException(409, "Native context changed; read the current association before capture")
        if before.state == "ready" and row.content_hash == digest:
            # A cloud save/version change with identical target content is not
            # replacement evidence. In particular, do not supersede a result's
            # own input merely because its expected write-back was later saved.
            row.external_version, row.revision = body.external_version, row.revision + 1
            await session.commit()
            return await _projection(session, row)
        pending = (row.metadata_ or {}).get("pending_capture")
        if pending and before.state == "processing" and pending.get("hash") != digest:
            raise HTTPException(409, "The previous native capture is still processing")
        capture = await _store_snapshot(session, row, body.content, lineage=f"native:{row.id}:context")
        row, _ = await _context(session, identifier=identifier, body=body, auth=actor)
        row.metadata_ = {**row.metadata_, "pending_capture": {"file_id": capture.id,
            "hash": digest, "external_version": body.external_version}}
        await session.commit()
        return await _projection(session, row)


async def resolve_native_inputs(*, body, auth, session):
    """Called by canonical admission, not a separate Office execution path."""
    files = list(body.vault_file_ids)
    references: dict[str, NativeContextReference] = {}
    for reference in body.native_contexts:
        if reference.context_id in references and reference != references[reference.context_id]:
            raise HTTPException(422, "Conflicting references to the same native context")
        references[reference.context_id] = reference
    # All callers acquire row locks in the same order, regardless of which
    # host supplied their references. A ready projection retains these locks.
    for reference in sorted(references.values(), key=lambda item: item.context_id):
        row, _ = await _context(session, identifier=reference.context_id, body=reference, auth=auth)
        state = await _projection(session, row)
        if row.conversation_id != body.conversation_id or row.workspace_id != body.workspace_id:
            raise HTTPException(409, "The native context belongs to another conversation")
        if state.state != "ready" or row.revision != reference.expected_revision:
            raise HTTPException(409, "Current native material is not ready or its revision changed")
        files.append(row.current_capture_file_id)
    return body.model_copy(update={"vault_file_ids": list(dict.fromkeys(files))})


async def correct_captured_table(*, identifier, body: NativeCorrectionIn, auth, session_factory):
    """Use explicit human edits, not a model's claim that a source was corrected.

    Diff a screened full range against the last verified applied result. Headers,
    subject labels, derived values and formulas are not arbitrary edit targets.
    Existing cell revisions, correction provenance and deterministic dependency
    invalidation remain the sole result implementation.
    """
    from cyrenza.cre.tabular import TabularDomainError, build_tabular_output_context
    from cyrenza.cre.tabular_structure import _require_editable_review, update_work_schedule_cell
    from cyrenza.cre.work_authority import admit_evidence
    from cyrenza.models import ArtifactRow
    from cyrenza.security.tabular_access import require_tabular_access
    from cyrenza.vault.storage import read_file_bytes

    async with owned_stream_session(factory=session_factory, tenant_id=auth.tenant_id, stream_id="native:" + identifier) as session:
        row, actor = await _context(session, identifier=identifier, body=body, auth=auth)
        state = await _projection(session, row)
        if row.host != "excel" or state.state != "ready" or row.revision != body.expected_revision:
            raise HTTPException(409, "A current screened Excel capture is required for this correction")
        edit = await _load_edit(session, row, body.applied_edit_id)
        if edit.status != "applied" or edit.result_basis["result"]["kind"] != "tabular":
            raise HTTPException(409, "The correction must refer to a verified applied table")
        receipt = (edit.result_basis or {}).get("professional_correction")
        if receipt:
            if receipt["capture_revision"] != row.revision or receipt["capture_file_id"] != row.current_capture_file_id or receipt["reason"] != body.reason:
                raise HTTPException(409, "This applied table already has a different correction; retrieve current work")
            return NativeCorrectionOut(**{key: value for key, value in receipt.items() if key != "reason"})
        active = await session.scalar(select(NativeEditRow.id).where(NativeEditRow.context_id == row.id,
            NativeEditRow.status.in_(["applying", "uncertain"])).limit(1))
        if active:
            raise HTTPException(409, "Reconcile the issued native change before recording a correction")
        reference = NativeResultRef(**edit.result_basis["result"])
        access = await require_tabular_access(tabular_id=reference.id, auth=actor, session=session,
            min_role="editor", require_mutable=True)
        try:
            await _require_editable_review(session, work=access.work, review=access.review)
            fingerprint, current = await _result(session, actor, row, reference)
            baseline = NativeGrid.model_validate(edit.operation["after"])
            if fingerprint != edit.result_basis["fingerprint"] or current != baseline:
                raise HTTPException(409, "The table changed since it was applied; retrieve current work before correcting it")
            capture, _ = await _ready_capture(session, row, row.current_capture_file_id)
            raw = await read_file_bytes(capture.storage_path, backend=capture.storage_backend)
            if hashlib.sha256(raw).hexdigest() != row.content_hash:
                raise HTTPException(409, "The retained correction capture failed its content check")
            observed = NativeGrid.model_validate_json(raw)
            if (len(observed.values) != len(baseline.values) or len(observed.values[0]) != len(baseline.values[0])
                    or observed.formulas != baseline.formulas or observed.values[0] != baseline.values[0]
                    or [values[0] for values in observed.values] != [values[0] for values in baseline.values]):
                raise HTTPException(409, "The table layout or formulas changed; no values were corrected")
            table = await build_tabular_output_context(session, access.review)
            changes = []
            for r, subject in enumerate(table["rows"], 1):
                for c, column in enumerate(table["columns"], 1):
                    value = observed.values[r][c]
                    if value == baseline.values[r][c] and type(value) is type(baseline.values[r][c]):
                        continue
                    if column["mode"] not in {"extraction", "manual"}:
                        raise HTTPException(409, "Correct the underlying inputs, not derived or interpreted cells")
                    numeric = column["data_type"] in {"integer", "number", "money", "percent", "area", "rent_per_area", "cap_rate", "ltv", "dscr", "debt_yield", "duration"}
                    if value is not None:
                        kind = column["data_type"]
                        valid = (type(value) in {int, float} and (kind != "integer" or type(value) is int)) if numeric else (
                            type(value) is bool if kind == "boolean" else
                            isinstance(value, str) and kind in {"text", "long_text", "date", "datetime", "currency", "enum"})
                        if valid and kind in {"date", "datetime"}:
                            try:
                                if not isinstance(value, str):
                                    raise ValueError("A date correction must be text")
                                (date if kind == "date" else datetime).fromisoformat(value)
                            except ValueError:
                                valid = False
                        if not valid:
                            raise HTTPException(422, "A corrected value does not match its established column type")
                    changes.append((subject["cells"][column["key"]], value))
            if not changes:
                raise HTTPException(409, "The current capture contains no changed input values")
            # Reuse canonical evidence admission for future ACL/currentness
            # checks, without making this correction another document subject.
            await admit_evidence(session, work=access.work, user_id=actor.user_id,
                caller_role=actor.role, vault_file_id=capture.id, role="supporting",
                reason="Captured professional correction: " + body.reason)
            for cell, value in changes:
                corrected = await update_work_schedule_cell(session, work=access.work, review=access.review,
                    cell_id=cell["cell_id"], user_id=actor.user_id,
                    changes={"expected_revision": cell["revision_number"], "value": value, "display_value": None,
                        "reason": body.reason}, fields_set={"value", "display_value"})
                corrected.provenance_sources = [
                    {**source, "native_context_id": row.id, "vault_file_id": capture.id,
                        "content_hash": capture.content_hash, "capture_revision": row.revision,
                        "input_authority": "authenticated_professional_input"}
                    if source.get("source_type") == "professional_correction" else source
                    for source in corrected.provenance_sources]
            # Retain old bytes/history while making their outdated basis explicit.
            artifacts = (await session.scalars(select(ArtifactRow).where(
                ArtifactRow.tenant_id == actor.tenant_id, ArtifactRow.conversation_id == row.conversation_id,
                ArtifactRow.workspace_id == row.workspace_id, ArtifactRow.deleted_at.is_(None)))).all()
            for artifact in artifacts:
                if any(claim.get("tabular_id") == access.review.id for claim in
                        ((artifact.metadata_ or {}).get("tabular_document") or {}).get("claims", [])):
                    artifact.metadata_ = {**(artifact.metadata_ or {}), "is_stale": True,
                        "stale_reason": "Professional input changed the supporting table"}
            receipt = NativeCorrectionOut(context_id=row.id, tabular_id=access.review.id,
                capture_file_id=capture.id, capture_revision=row.revision,
                changed_cell_ids=[cell["cell_id"] for cell, _ in changes])
            edit.result_basis = {**edit.result_basis, "professional_correction": {**receipt.model_dump(), "reason": body.reason}}
            await session.commit()
            return receipt
        except (LookupError, TabularDomainError, ValidationError) as exc:
            await session.rollback()
            raise HTTPException(409, str(exc)) from exc


async def _result(session, auth, context, reference, *, require_current=True):
    from cyrenza.cre.tabular import build_tabular_output_context
    from cyrenza.cre.tabular_outputs import rendered_document_basis
    from cyrenza.models import ArtifactRow, MessageRow, TabularTableRow
    from cyrenza.security.derived_access import require_artifact_evidence_access
    from cyrenza.security.tabular_access import require_tabular_access

    if reference.kind == "tabular":
        access = await require_tabular_access(tabular_id=reference.id, auth=auth, session=session)
        review: TabularTableRow = access.review
        if review.workspace_id != context.workspace_id:
            raise HTTPException(404, "Native result not found")
        # Association is to an actual result of this conversation, not merely
        # a table in the same account or a forged hidden document property.
        messages = (await session.scalars(select(MessageRow).where(MessageRow.tenant_id == auth.tenant_id,
            MessageRow.conversation_id == context.conversation_id, MessageRow.role == "assistant"))).all()
        from cyrenza.pipeline.presentation import project_assistant_results

        if not any((item.get("presentation") or {}).get("reference", {}).get("kind") == "tabular"
                and item["presentation"]["reference"].get("id") == review.id
                for message in messages for item in project_assistant_results(message.tool_calls)):
            raise HTTPException(404, "The table is not a result of this conversation")
        if not require_current:
            return _hash([review.id, review.version]), NativeGrid(values=[[""]])
        table = await build_tabular_output_context(session, review)
        if require_current and (review.status in {"running", "archived"} or table.get("exceptions") or any(
                cell.get("execution_status") != "completed" or cell.get("is_stale") or cell.get("flag")
                for row in table.get("rows", []) for cell in row.get("cells", {}).values())):
            raise HTTPException(409, "The table is incomplete or outdated")
        values = [["Subject"] + [col["label"] for col in table["columns"]]]
        values += [[row["label"]] + [row["values"].get(col["key"]) for col in table["columns"]] for row in table["rows"]]
        try:
            after = NativeGrid(values=values)
        except ValidationError as exc:
            raise HTTPException(409, "This result cannot be represented safely in the bounded native table target") from exc
        if any(isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "'"))
                for values_row in after.values for value in values_row):
            # Until the actual Office adapter's literal-text insertion is
            # independently accepted, do not issue formula-like values that
            # Excel might execute before read-back could detect the mistake.
            raise HTTPException(409, "Formula-like text requires a verified native literal-text adapter; no change was issued")
        return table["basis_fingerprint"], after
    artifact = await session.get(ArtifactRow, reference.id, populate_existing=True)
    if (not artifact or artifact.tenant_id != auth.tenant_id or artifact.conversation_id != context.conversation_id
            or artifact.workspace_id != context.workspace_id or artifact.deleted_at):
        raise HTTPException(404, "Native document not found")
    await require_artifact_evidence_access(artifact_id=artifact.id, auth=auth, session=session)
    if not require_current:
        return _hash([artifact.id, artifact.version, artifact.storage_path]), NativeText(text="")
    if require_current and (not artifact.is_latest or (artifact.metadata_ or {}).get("is_stale")
            or (artifact.metadata_ or {}).get("stale")):
        raise HTTPException(409, "The document version is outdated")
    manifest = (artifact.metadata_ or {}).get("tabular_document") or {}
    try:
        contents = rendered_document_basis(manifest)
    except ValueError as exc:
        raise HTTPException(409, "The retained document text failed its rendering receipt check") from exc
    if not contents["contents_read"]:
        raise HTTPException(409, "This document has no retained structured text for safe native replacement")
    basis = _hash([artifact.id, artifact.version, artifact.storage_path, artifact.metadata_])
    try:
        after_text = NativeText(text=contents["content"])
    except ValidationError as exc:
        raise HTTPException(409, "The document exceeds the bounded native text target") from exc
    return basis, after_text


def _edit_out(edit, *, operation=False):
    return NativeEditOut(id=edit.id, context_id=edit.context_id, state=edit.status,
        base_revision=edit.base_revision, after_hash=edit.after_hash,
        operation=edit.operation if operation else None,
        verification="client_readback_matched" if edit.status in {"applied", "outdated"}
            else "client_readback_conflict" if edit.status == "conflict" else "not_observed")


async def plan_edit(*, identifier, body: NativePlanIn, auth, session_factory):
    async with owned_stream_session(factory=session_factory, tenant_id=auth.tenant_id, stream_id="native:" + identifier) as session:
        row, actor = await _context(session, identifier=identifier, body=body, auth=auth)
        state = await _projection(session, row)
        if row.host not in {"excel", "word"} or (row.host == "excel") != (body.result.kind == "tabular"):
            raise HTTPException(422, "Only the corresponding table/document result can be applied to this target")
        key = _hash(body.idempotency_key)
        existing = await session.scalar(select(NativeEditRow).where(NativeEditRow.context_id == row.id,
            NativeEditRow.idempotency_key == key))
        if existing:
            if existing.result_basis["result"] != body.result.model_dump() or existing.base_revision != body.expected_revision:
                raise HTTPException(409, "This native edit key already identifies another change")
            return _edit_out(existing)
        if state.state != "ready" or row.revision != body.expected_revision:
            raise HTTPException(409, "The native target must have a current clean capture before planning a change")
        basis, after = await _result(session, actor, row, body.result)
        active = await session.scalar(select(NativeEditRow.id).where(NativeEditRow.context_id == row.id,
            NativeEditRow.status.in_(["applying", "uncertain"])).limit(1))
        if active:
            raise HTTPException(409, "A prior native change has an uncertain outcome; read it back before another change")
        edit = NativeEditRow(tenant_id=actor.tenant_id, context_id=row.id, owner_id=actor.user_id,
            idempotency_key=key, base_revision=row.revision, base_capture_file_id=row.current_capture_file_id,
            result_basis={"result": body.result.model_dump(), "fingerprint": basis},
            operation={"kind": "replace_table_values" if row.host == "excel" else "replace_target_text",
                "target_id": row.target_id, "before_hash": row.content_hash, "external_version": row.external_version,
                "after": after.model_dump(), "strings_are_literal": True, "scope": "bound_target_only"},
            after_hash=hashlib.sha256(content_bytes(after)).hexdigest(), status="planned")
        session.add(edit)
        await session.commit()
        return _edit_out(edit)


async def _load_edit(session, row, identifier):
    edit = await session.get(NativeEditRow, identifier, populate_existing=True)
    if not edit or edit.context_id != row.id or edit.tenant_id != row.tenant_id or edit.owner_id != row.owner_id:
        raise HTTPException(404, "Native change not found")
    return edit


async def begin_edit(*, identifier, edit_id, body: NativeBeginIn, auth, session_factory):
    async with owned_stream_session(factory=session_factory, tenant_id=auth.tenant_id, stream_id="native:" + identifier) as session:
        row, actor = await _context(session, identifier=identifier, body=body, auth=auth)
        observed = await _projection(session, row)
        if observed.state != "ready":
            raise HTTPException(409, "A newer native capture is not ready; the prior target cannot be overwritten")
        edit = await _load_edit(session, row, edit_id)
        if edit.status != "planned":
            # Once the apply payload may have left the server, do not return
            # it a second time. The client must reconcile by read-back.
            if edit.status == "applying":
                edit.status = "uncertain"
                await session.commit()
            return _edit_out(edit)
        other = await session.scalar(select(NativeEditRow.id).where(NativeEditRow.context_id == row.id,
            NativeEditRow.id != edit.id, NativeEditRow.status.in_(["applying", "uncertain"])).limit(1))
        if other:
            raise HTTPException(409, "Another native change must be reconciled before applying this one")
        created = edit.created_at.replace(tzinfo=UTC) if edit.created_at.tzinfo is None else edit.created_at
        basis, _ = await _result(session, actor, row, NativeResultRef(**edit.result_basis["result"]))
        after_values = (edit.operation.get("after") or {}).get("values")
        range_changed = isinstance(body.content, NativeGrid) and (
            not after_values or len(after_values) != len(body.content.values)
            or len(after_values[0]) != len(body.content.values[0]))
        if (created < datetime.now(UTC) - timedelta(minutes=15) or row.revision != edit.base_revision
                or body.expected_revision != row.revision or body.external_version != row.external_version
                or hashlib.sha256(content_bytes(body.content)).hexdigest() != row.content_hash
                or basis != edit.result_basis["fingerprint"] or range_changed):
            edit.status = "conflict"
            await session.commit()
            return _edit_out(edit)
        edit.status = "applying"
        await session.commit()
        return _edit_out(edit, operation=True)


async def observe_edit(*, identifier, edit_id, body: NativeReadbackIn, auth, session_factory):
    async with owned_stream_session(factory=session_factory, tenant_id=auth.tenant_id, stream_id="native:" + identifier) as session:
        row, actor = await _context(session, identifier=identifier, body=body, auth=auth)
        await _projection(session, row)
        edit = await _load_edit(session, row, edit_id)
        if edit.status in {"applied", "outdated", "conflict"}:
            if edit.status in {"applied", "outdated"} and hashlib.sha256(content_bytes(body.content)).hexdigest() != edit.after_hash:
                raise HTTPException(409, "A confirmed native read-back cannot be replaced by another observation")
            return _edit_out(edit)
        if edit.status not in {"applying", "uncertain"}:
            raise HTTPException(409, "The native change has not been issued")
        # Effect observations use a distinct lineage. Applying a result must
        # not supersede its own input evidence or make itself stale.
        capture = await _store_snapshot(session, row, body.content, lineage=f"native:{row.id}:edit:{edit.id}")
        row, actor = await _context(session, identifier=identifier, body=body, auth=actor)
        capture, state = await _ready_capture(session, row, capture.id)
        if state != "ready":
            return _edit_out(edit)  # Same receipt/snapshot can be retried after screening.
        edit.observed_file_id = capture.id
        digest = hashlib.sha256(content_bytes(body.content)).hexdigest()
        pending = (row.metadata_ or {}).get("pending_capture")
        if row.revision != body.expected_revision or body.expected_revision != edit.base_revision or pending:
            # A delayed observation cannot roll back a newer captured revision.
            edit.status = "conflict"
            await session.commit()
            return _edit_out(edit)
        if digest != edit.after_hash:
            edit.status = "conflict"
        else:
            try:
                current, _ = await _result(session, actor, row, NativeResultRef(**edit.result_basis["result"]))
                edit.status = "applied" if current == edit.result_basis["fingerprint"] else "outdated"
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                edit.status = "outdated"
            row.result_kind, row.result_id = edit.result_basis["result"]["kind"], edit.result_basis["result"]["id"]
        # Even a mismatch is newly observed content, not permission to keep
        # serving the earlier target as current. Its client-observation status
        # remains explicit and does not mutate the canonical result/evidence.
        row.current_capture_file_id, row.content_hash = capture.id, digest
        row.external_version, row.revision = body.external_version, row.revision + 1
        await session.commit()
        return _edit_out(edit)
