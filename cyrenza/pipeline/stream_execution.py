"""Lifetime of the existing Assistant stream, separate from its HTTP reader.

This is process supervision, not a second execution engine or durable queue.
The source owns its database session and persists through the existing
accumulator/snapshot/message path. Process death still requires interruption
recovery; this module never replays potentially consequential tool calls.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing, asynccontextmanager
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from cyrenza.observability.task_manager import spawn
from cyrenza.pipeline.sse_accumulator import sse_frame

_active: dict[str, StreamExecution] = {}


class StreamOwnershipLostError(RuntimeError):
    """An execution may not continue on a reconnected, unowned DB session."""


class ToolRoundCheckpoint(BaseModel):
    """Private continuation of this turn, never a second work identity."""

    model_config = ConfigDict(extra="forbid")
    version: int = 1
    phase: Literal["ready", "awaiting_draft_receipt", "awaiting_tabular_receipt"] = "ready"
    next_round: int = Field(ge=1, lt=8)
    model_id: str
    contract_hash: str
    context_hash: str
    basis: dict[str, str]
    messages: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    turn_results: dict[str, list[dict[str, Any]]]
    tool_timings: list[dict[str, Any]]
    round_tokens: list[dict[str, Any]]
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    thinking_tokens: int = Field(ge=0)
    thinking: str
    thinking_blocks: list[str]
    block_index: int = Field(ge=0)
    text: str = ""
    delivered_tokens: int = Field(default=0, ge=0)
    citations: dict[str, Any] = Field(default_factory=dict)
    reconciled_call_ids: list[str] = Field(default_factory=list)


def continuation_contract_hash(system_prompt: str, tool_defs: list) -> str:
    from cyrenza.config import get_settings

    return hashlib.sha256(json.dumps({
        "prompt": system_prompt, "tools": tool_defs,
        "release": get_settings().release_commit_sha,
        "prose_delivery": "evidence-checked-before-delivery-v1",
        "capability_receipts": "pre-execution-rejection-v1",
    }, sort_keys=True).encode()).hexdigest()


def continuation_context_hash(receipt: dict | None, tool_calls: list[dict] | None = None) -> str:
    """Conversation text is checkpointed; other context must still agree."""
    receipt = receipt or {}
    produced = {
        call["artifact"]["artifact_id"] for call in tool_calls or []
        if call.get("name") == "professional_production"
        and isinstance(call.get("artifact"), dict) and call["artifact"].get("artifact_id")
    }
    updated_tables = set()
    for call in tool_calls or []:
        if call.get("name") != "tabular" or call.get("result_is_error") is not False:
            continue
        try:
            result = json.loads(call.get("result_content") or "")
        except (TypeError, ValueError):
            continue
        if (isinstance(result, dict) and isinstance(result.get("execution"), dict)
                and result["execution"].get("run_id") and result.get("tabular_id")):
            updated_tables.add(result["tabular_id"])
    # This turn's own files are verified by their persisted byte/source basis.
    # Their newly appearing history entries are not a change to input context.
    items = [item for item in receipt.get("items", []) if item.get("source_type") != "conversation"
             and not (item.get("source_type") == "artifact" and item.get("source_id") in produced)
             and not (item.get("source_type") == "tabular" and item.get("source_id") in updated_tables)]
    providers = {key: value for key, value in receipt.get("provider_states", {}).items() if key != "conversation"}
    if produced and providers.get("artifacts") in {"found", "empty"}:
        providers["artifacts"] = "found" if any(item.get("source_type") == "artifact" for item in items) else "empty"
    return hashlib.sha256(json.dumps({
        "items": items,
        "providers": providers,
    }, sort_keys=True).encode()).hexdigest()


def tool_round_can_resume(tool_calls: list[dict]) -> bool:
    """Enable continuation only for capability families with a proven basis.

    Other capabilities keep working normally; they do not gain automatic
    recovery by sharing the tool-result shape. External research, institutional
    publication, analysis and artifact-version bases still need dedicated proof.
    """
    if not tool_calls:
        return False
    for call in tool_calls:
        if call.get("name") not in {"deal_context", "vault_evidence", "tabular", "professional_production", "transaction_analysis"}:
            return False
        if "result_content" not in call or call.get("result_truncated"):
            return False
        if call.get("result_is_error") is not False:
            if (call.get("result_is_error") is True and call.get("effect_not_started") is True
                    and call.get("result_error_code") == "validation_error"):
                # Preserve the rejected request and error for the model; do
                # not repeat it or interpret a domain/provider failure as a
                # no-effect receipt. Later completed effects keep their full
                # version, byte and authorization checks below.
                continue
            return False
        if call["name"] == "deal_context" and any((call.get("input") or {}).get(key) for key in ("context", "intake_id", "vault_file_ids")):
            return False
        if call["name"] == "professional_production":
            try:
                document = json.loads(call["result_content"])
            except (TypeError, ValueError):
                return False
            if not isinstance(document, dict) or document.get("material_state") != "conversation_working_material" or not document.get("artifact_id"):
                return False
        if call["name"] == "tabular":
            try:
                result = json.loads(call["result_content"])
            except (TypeError, ValueError):
                return False
            if not isinstance(result, dict):
                return False
            execution = result.get("execution")
            if execution is not None and (
                    not isinstance(execution, dict) or not execution.get("run_id")
                    or execution.get("status") != "completed"):
                # Pending dispatches belong to awaiting_tabular_receipt,
                # not a ready checkpoint or a model-visible completed result.
                return False
        if call["name"] == "transaction_analysis":
            try:
                result = json.loads(call["result_content"])
                run = result.get("run", {}) if isinstance(result, dict) else {}
            except (TypeError, ValueError):
                return False
            if (call.get("input") or {}).get("kind") != "valuation" or not isinstance(run, dict):
                return False
            if not run.get("valuation_run_id") or run.get("status") != "completed" or run.get("review_status") != "pending":
                return False
            if run.get("methods") != ["direct_capitalization"] or run.get("market_evidence"):
                return False
    return True


async def verify_checkpoint_document(artifact) -> None:
    """Read an exact produced draft without rendering it again or approving it."""
    from cyrenza.vault.storage import artifact_storage_receipt, file_chunk_iterator

    metadata = artifact.metadata_ or {}
    if metadata.get("storage_receipt") != artifact_storage_receipt():
        raise ValueError("The document storage location changed")
    expected = metadata.get("content_sha256")
    if not isinstance(expected, str) or len(expected) != 64 or not artifact.size_bytes:
        raise ValueError("The document has no verifiable content receipt")
    if metadata.get("material_state") != "conversation_working_material" or artifact.deal_id or artifact.parent_artifact_id or not artifact.is_latest:
        raise ValueError("This document's authority requires a separate recovery check")
    digest = hashlib.sha256()
    size = 0
    try:
        async with asyncio.timeout(30):
            async with aclosing(file_chunk_iterator(
                artifact.storage_path, backend=metadata["storage_receipt"]["backend"],
            )) as chunks:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > artifact.size_bytes:
                        raise ValueError("The stored document changed size")
                    digest.update(chunk)
    # rationale: any object-store failure makes the completed file unverified;
    # do not recreate a document or treat an unavailable object as successful.
    except Exception as exc:
        raise ValueError("The produced document could not be verified") from exc
    if size != artifact.size_bytes or digest.hexdigest() != expected:
        raise ValueError("The produced document no longer matches its saved bytes")


async def continuation_basis(*, session, auth, tool_calls: list) -> dict[str, str]:
    """Fingerprint current material records after completed domain effects.

    Access is independently rechecked. Fingerprints contain no source content;
    any missing/replaced/changed record prevents reuse of a saved tool result.
    """
    from sqlalchemy import inspect, select

    from cyrenza.models import (
        ArtifactProvenanceRow,
        ArtifactRow,
        DealDocumentRow,
        DealRow,
        DealValuationRunRow,
        ProfessionalWorkRow,
        TabularCellRow,
        TabularCellSourceRow,
        TabularColumnRow,
        TabularRunRow,
        TabularSubjectRow,
        TabularSubjectSourceRow,
        TabularTableRow,
        VaultFileRow,
    )
    from cyrenza.security.derived_access import evidence_references, require_material_access

    refs = set(evidence_references(tool_calls))
    valuations = {}
    for kind, identifier in list(refs):
        if kind != "valuation":
            continue
        run = await session.get(DealValuationRunRow, identifier, populate_existing=True)
        if run is None or run.tenant_id != auth.tenant_id or run.status != "completed" or run.review_status != "pending":
            raise ValueError("The valuation is not a completed pending-review result")
        if run.methods != ["direct_capitalization"] or run.market_evidence:
            raise ValueError("This valuation method requires separate continuation proof")
        refs.update(evidence_references(run.source_snapshot))
        field_ids = set((run.source_snapshot or {}).get("field_ids") or [])
        if not field_ids:
            raise ValueError("The valuation has no admitted field basis")
        from cyrenza.cre.valuation import _field_snapshot, _load_admitted_fields

        deal = await session.get(DealRow, run.deal_id, populate_existing=True)
        if deal is None or deal.tenant_id != auth.tenant_id:
            raise ValueError("The valuation matter is unavailable")
        # Reuse the method's admission checks, including currency and source
        # locators, rather than inventing another definition of an admitted fact.
        fields_by_id, sources_by_field = await _load_admitted_fields(
            session, deal=deal, field_ids=sorted(field_ids), currency=run.currency,
        )
        fields = [{column.key:getattr(fields_by_id[field_id], column.key) for column in inspect(fields_by_id[field_id]).mapper.column_attrs} for field_id in sorted(field_ids)]
        sources = sorted([source for field_sources in sources_by_field.values() for source in field_sources], key=lambda source: source.id)
        saved_fields = {item["field_id"]: item for item in run.source_snapshot.get("fields", [])}
        for field_id in field_ids:
            current = _field_snapshot(fields_by_id[field_id], sources_by_field[field_id])
            if json.dumps(current, sort_keys=True, default=str) != json.dumps(saved_fields.get(field_id), sort_keys=True, default=str):
                raise ValueError("The valuation no longer matches its admitted source basis")
        refs.update(("deal_document", source.deal_document_id) for source in sources if source.deal_document_id)
        work = await session.get(ProfessionalWorkRow, run.professional_work_id, populate_existing=True)
        if work is None or work.tenant_id != auth.tenant_id:
            raise ValueError("Valuation authority is unavailable")
        valuations[identifier] = {"fields":fields,
            "sources":[{column.key:getattr(source, column.key) for column in inspect(source).mapper.column_attrs} for source in sources],
            "work":{column.key:getattr(work, column.key) for column in inspect(work).mapper.column_attrs}}
    for kind, identifier in list(refs):
        if kind == "deal_document":
            document = await session.get(DealDocumentRow, identifier, populate_existing=True)
            if document is None or document.tenant_id != auth.tenant_id:
                raise ValueError("A source document is unavailable")
            refs.add(("vault", document.vault_file_id))
    artifact_ids = [identifier for kind, identifier in refs if kind == "artifact"]
    provenance = {}
    for identifier in artifact_ids:
        artifact = await session.get(ArtifactRow, identifier, populate_existing=True)
        if artifact is None or artifact.tenant_id != auth.tenant_id:
            raise ValueError("The produced document is unavailable")
        inherited = set(evidence_references(artifact.metadata_ or {}))
        # A draft derived from another artifact needs recursive version proof;
        # do not silently treat that second document as current by access alone.
        if any(kind == "artifact" and source != identifier for kind, source in inherited):
            raise ValueError("This draft's inherited document versions require reconciliation")
        refs.update(inherited)
        sources = (await session.scalars(select(ArtifactProvenanceRow).where(
            ArtifactProvenanceRow.tenant_id == auth.tenant_id,
            ArtifactProvenanceRow.artifact_id == identifier,
        ).order_by(ArtifactProvenanceRow.id))).all()
        provenance[identifier] = [
            {column.key: getattr(source, column.key) for column in inspect(source).mapper.column_attrs}
            for source in sources
        ]
        refs.update(("vault", source.source_file_id) for source in sources if source.source_file_id)
    await require_material_access(references=refs, auth=auth, session=session)
    models = {"vault": VaultFileRow, "deal": DealRow, "deal_document": DealDocumentRow,
              "artifact": ArtifactRow, "tabular": TabularTableRow, "valuation": DealValuationRunRow}
    basis = {}
    for kind, identifier in sorted(refs):
        model = models.get(kind)
        if model is None:
            raise ValueError("Unresolved material cannot authorize continuation")
        row = await session.get(model, identifier, populate_existing=True)
        if row is None or row.tenant_id != auth.tenant_id:
            raise ValueError("Continuation material is unavailable")
        if kind == "vault" and not row.is_latest:
            raise ValueError("Continuation evidence has a newer version")
        if kind == "artifact":
            await verify_checkpoint_document(row)
            basis[f"artifact:{identifier}:sources"] = hashlib.sha256(json.dumps(
                provenance.get(identifier, []), sort_keys=True, default=str,
            ).encode()).hexdigest()
        if kind == "valuation":
            basis[f"valuation:{identifier}:inputs"] = hashlib.sha256(json.dumps(
                valuations[identifier], sort_keys=True, default=str,
            ).encode()).hexdigest()
        data = {column.key: getattr(row, column.key) for column in inspect(row).mapper.column_attrs}
        if kind == "artifact":
            # Asynchronous thumbnail completion changes presentation, not the
            # produced file, its evidence or its professional review status.
            data.pop("preview_url", None)
            # The completion receipt binds this same artifact; exclude only
            # that self-reference when calculating its immutable result basis.
            metadata = dict(data.get("metadata_") or {})
            metadata.pop("assistant_effect_receipt", None)
            data["metadata_"] = metadata
        basis[f"{kind}:{identifier}"] = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
        if kind == "tabular":
            # Cell workers can commit values between table-level revisions.
            # Include their authoritative child records, using bounded
            # streaming reads rather than retaining a second grid in memory.
            children = (
                (TabularSubjectRow, TabularSubjectRow.tabular_id == identifier),
                (TabularColumnRow, TabularColumnRow.tabular_id == identifier),
                (TabularCellRow, TabularCellRow.tabular_id == identifier),
                (TabularRunRow, TabularRunRow.tabular_id == identifier),
                (TabularCellSourceRow, TabularCellSourceRow.cell_id.in_(
                    select(TabularCellRow.id).where(TabularCellRow.tabular_id == identifier))),
                (TabularSubjectSourceRow, TabularSubjectSourceRow.row_id.in_(
                    select(TabularSubjectRow.id).where(TabularSubjectRow.tabular_id == identifier))),
            )
            for child, predicate in children:
                digest = hashlib.sha256()
                statement = select(child.__table__).where(child.tenant_id == auth.tenant_id, predicate).order_by(child.id)
                records = await session.stream(statement.execution_options(yield_per=200))
                try:
                    async for record in records.mappings():
                        digest.update(json.dumps(dict(record), sort_keys=True, default=str).encode())
                        digest.update(b"\n")
                finally:
                    await records.close()
                basis[f"tabular:{identifier}:{child.__tablename__}"] = digest.hexdigest()
    return basis


def completed_round_checkpoint(metadata: dict, snapshot) -> ToolRoundCheckpoint | None:
    """A new intent or public text invalidates the previous safe boundary."""
    raw = metadata.get("restart_checkpoint")
    if not isinstance(raw, dict) or metadata.get("restart_blocked"):
        return None
    try:
        checkpoint = ToolRoundCheckpoint.model_validate(raw)
    except ValueError:
        return None
    if checkpoint.version != 1 or checkpoint.tool_calls != snapshot.tool_calls or checkpoint.text != snapshot.content:
        return None
    if checkpoint.phase != "ready":
        return None
    if not tool_round_can_resume(checkpoint.tool_calls):
        return None
    return checkpoint


async def save_tool_round_checkpoint(*, session, stream_id: str, auth, checkpoint: ToolRoundCheckpoint) -> None:
    from sqlalchemy import select

    from cyrenza.models import MessageRow, StreamingMessageSnapshotRow
    from cyrenza.pipeline.stream_persistence import StreamCheckpointError

    # Domain changes, returned results and continuation are committed in the
    # same transaction on the owned connection. A prior uncertain effect is
    # not converted into a completed receipt by an independent JSON writer.
    instruction = await session.scalar(select(MessageRow).where(
        MessageRow.tenant_id == auth.tenant_id, MessageRow.role == "user",
        MessageRow.metadata_["stream_id"].as_string() == stream_id,
    ).with_for_update().execution_options(populate_existing=True))
    snapshot = await session.get(StreamingMessageSnapshotRow, stream_id, populate_existing=True)
    if instruction is None or snapshot is None or snapshot.user_id != auth.user_id or snapshot.status != "streaming":
        raise StreamCheckpointError("The turn no longer accepts checkpoints")
    metadata = dict(instruction.metadata_ or {})
    if metadata.get("restart_blocked"):
        await session.commit()
        return
    # Bound private state rather than growing an unbounded second transcript.
    # A larger turn can finish normally, but is not eligible for this recovery.
    serialized = checkpoint.model_dump_json()
    if len(serialized.encode()) > 4 * 1024 * 1024:
        metadata.pop("restart_checkpoint", None)
        instruction.metadata_ = metadata
        await session.commit()
        return
    metadata["restart_checkpoint"] = json.loads(serialized)
    instruction.metadata_ = metadata
    snapshot.tool_calls = checkpoint.tool_calls
    snapshot.content = checkpoint.text
    await session.commit()


async def produce_stream(
    *, body, auth, registry, worker_factory, reader_factory, redis,
    stream_id: str, pipeline, request_id: str | None = None,
    warning: bytes | None = None, restart: dict | None = None,
    slot_reserved: bool = False,
):
    """One execution/delivery contract for initial and safe restarted turns."""
    from cyrenza.config import get_settings
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.pipeline.sse_accumulator import _parse_sse_frame, accumulate_stream
    from cyrenza.pipeline.stream_persistence import disable_initial_restart, mark_snapshot_interrupted
    from cyrenza.security.derived_access import evidence_references, guard_stream_output

    async with owned_stream_session(factory=worker_factory, tenant_id=auth.tenant_id, stream_id=stream_id) as worker:
        if body._email_origin is not None and restart is None:
            from sqlalchemy import select

            from cyrenza.models import MessageRow

            instruction = await worker.scalar(select(MessageRow).where(MessageRow.tenant_id == auth.tenant_id,
                MessageRow.conversation_id == body.conversation_id,
                MessageRow.idempotency_key == body._email_origin["receipt_key"]).execution_options(populate_existing=True))
            if instruction is None or ((instruction.metadata_ or {}).get("email_intake") or {}).get("state") != "ready":
                raise StreamOwnershipLostError("This email instruction already left the dispatch boundary")
        if restart:
            from cyrenza.app_utils import require_workspace_member
            from cyrenza.assistant.instructions import _validate_tabular_context
            from cyrenza.routers.conversations import _owned_conversation_or_404
            from cyrenza.security.deal_access import require_deal_access

            await _owned_conversation_or_404(body.conversation_id, auth, worker)
            await require_workspace_member(body.workspace_id, auth, worker, min_role="editor")
            if body.deal_id:
                await require_deal_access(deal_id=body.deal_id, auth=auth, session=worker,
                                          min_role="viewer", allow_shared_read=True)
            if body.tabular_context:
                await _validate_tabular_context(body, auth, worker)

        references = set(evidence_references(body.model_dump()))
        if restart:
            references.update(tuple(item) for item in restart.get("authorization_references", []))

        async def private():
            if warning:
                yield warning
            kwargs = {"request": body, "auth": auth, "registry": registry, "db": worker,
                      "redis": redis, "stream_id": stream_id, "request_id": request_id}
            kwargs["stream_slot_reserved"] = slot_reserved
            if restart:
                kwargs["restart"] = restart
            async with aclosing(pipeline(**kwargs)) as stream:
                async for frame in stream:
                    yield frame

        async def checkpoint_public_output():
            crossed = False
            async with aclosing(project_public_stream(private(), material_references=references)) as public:
                async for frame in public:
                    parsed = _parse_sse_frame(frame)
                    terminal = bool(parsed and parsed[0] in {"user_action", "stream_error"})
                    if parsed and (terminal or (not crossed and parsed[0] in {"text_delta", "result"})):
                        await disable_initial_restart(session=worker, stream_id=stream_id, tenant_id=auth.tenant_id, terminal=terminal)
                        crossed = True
                    yield frame

        guarded = guard_stream_output(
            checkpoint_public_output(), auth=auth, session_factory=reader_factory, stream_id=stream_id,
            conversation_id=body.conversation_id, workspace_id=body.workspace_id,
            references=references, read_snapshot=False,
        )
        accumulated = accumulate_stream(
            guarded, stream_id=stream_id, redis=redis, tenant_id=auth.tenant_id,
            user_id=auth.user_id, conversation_id=body.conversation_id,
        )
        try:
            timeout_seconds = restart["remaining_seconds"] if restart else get_settings().streaming_timeout_seconds
            async with asyncio.timeout(timeout_seconds):
                async with aclosing(accumulated):
                    async for frame in accumulated:
                        yield frame
        finally:
            await worker.rollback()
            await mark_snapshot_interrupted(session=worker, stream_id=stream_id)
            await worker.commit()


@asynccontextmanager
async def owned_stream_session(*, factory, tenant_id: str, stream_id: str):
    """Fence the existing turn on the connection used for its actual writes.

    PostgreSQL releases the advisory lock after process/connection death.
    Checking connection identity on every transaction prevents an old worker
    from reconnecting and writing after its replacement has acquired ownership.
    SQLite is only the isolated test path; it is not ownership proof.
    """
    from sqlalchemy import event, text

    from cyrenza.db import _current_tenant_id, bind_tenant_to_session

    token = _current_tenant_id.set(tenant_id)
    try:
        engine = factory.kw["bind"]
        if engine.dialect.name != "postgresql":
            async with factory() as session:
                yield session
            return
        key = int.from_bytes(hashlib.sha256(
            f"assistant-turn:{tenant_id}:{stream_id}".encode(),
        ).digest()[:8], "big", signed=True)
        identity_query = text("SELECT pid, backend_start FROM pg_stat_activity WHERE pid = pg_backend_pid()")
        async with engine.connect() as connection:
            acquired = False
            identity = None
            try:
                acquired = bool(await connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}))
                if not acquired:
                    raise StreamOwnershipLostError("The Assistant turn already has an execution owner")
                identity = (await connection.execute(identity_query)).one()
                await connection.commit()
                async with factory(bind=connection) as session:
                    async def verify_owner():
                        if connection.invalidated or (await session.execute(identity_query)).one() != identity:
                            raise StreamOwnershipLostError("The Assistant turn lost its database ownership")

                    def check_owner(_session, _transaction, active_connection):
                        if (active_connection.execute(identity_query)).one() != identity:
                            raise StreamOwnershipLostError("The Assistant turn lost its database ownership")

                    event.listen(session.sync_session, "after_begin", check_owner)
                    session.info["verify_stream_owner"] = verify_owner
                    try:
                        await bind_tenant_to_session(session, tenant_id)
                        yield session
                    finally:
                        event.remove(session.sync_session, "after_begin", check_owner)
            finally:
                if acquired:
                    try:
                        await connection.rollback()
                        if connection.invalidated or (await connection.execute(identity_query)).one() != identity:
                            await connection.invalidate()
                        else:
                            await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                            await connection.commit()
                    # rationale: an unconfirmed unlock must discard the connection;
                    # never return a session-owned lock to the reusable pool.
                    except Exception:
                        await connection.invalidate()
    finally:
        _current_tenant_id.reset(token)


class StreamExecution:
    def __init__(
        self, *, stream_id: str, tenant_id: str, user_id: str,
        source: Callable[[], AsyncGenerator[bytes, None]],
    ) -> None:
        if stream_id in _active:
            raise ValueError("Stream already executing")
        self.stream_id = stream_id
        self.tenant_id = tenant_id
        self.user_id = user_id
        self._source = source
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)
        self._changed = asyncio.Event()
        self._attached = True
        self._finished = False
        self._started = False
        self._cancel_requested = False
        _active[stream_id] = self
        self.task = spawn("assistant_stream", self._run())
        self.task.add_done_callback(self._done)

    def _done(self, _task: asyncio.Task) -> None:
        _active.pop(self.stream_id, None)
        self._finished = True
        self._changed.set()

    def _error(self, code: str, message: str, *, recoverable: bool) -> bytes:
        return sse_frame("stream_error", "", json.dumps({
            "stream_id": self.stream_id, "error_code": code,
            "error_message": message, "recoverable": recoverable,
        }))

    def _publish(self, frame: bytes) -> None:
        if not self._attached:
            return
        if self._queue.full():
            # Never let a slow browser hold production or grow memory without
            # bound. Persisted replay remains the source for missed results.
            while not self._queue.empty():
                self._queue.get_nowait()
            self._attached = False
            frame = self._error(
                "DELIVERY_INTERRUPTED",
                "The connection fell behind. Reconnect to recover the response.",
                recoverable=True,
            )
        self._queue.put_nowait(frame)
        self._changed.set()

    async def _run(self) -> None:
        self._started = True
        try:
            async with aclosing(self._source()) as source:
                async for frame in source:
                    if self._cancel_requested:
                        raise asyncio.CancelledError
                    self._publish(frame)
        except asyncio.CancelledError:
            self._publish(self._error(
                "EXECUTION_INTERRUPTED", "The response was stopped.", recoverable=False,
            ))
            raise
        # rationale: preserve an explicit public failure for any producer error;
        # re-raise to the existing supervisor for private diagnostics/metrics.
        except Exception:
            self._publish(self._error(
                "EXECUTION_INTERRUPTED",
                "The response stopped before completion. Reopen it to inspect saved work.",
                recoverable=True,
            ))
            raise

    def cancel(self) -> None:
        if self._cancel_requested:
            return
        self._cancel_requested = True
        if self._started:
            self.task.cancel()

    async def frames(self) -> AsyncGenerator[bytes, None]:
        """Closing this subscription detaches delivery, not execution."""
        try:
            while True:
                self._changed.clear()
                while not self._queue.empty():
                    yield self._queue.get_nowait()
                if self._finished or not self._attached:
                    return
                await self._changed.wait()
        finally:
            self._attached = False
            while not self._queue.empty():
                self._queue.get_nowait()


def cancel_execution(stream_id: str, *, tenant_id: str, user_id: str) -> asyncio.Task | None:
    """Only the submitting principal may stop a live turn, including pre-token."""
    execution = _active.get(stream_id)
    if execution is None or (execution.tenant_id, execution.user_id) != (tenant_id, user_id):
        return None
    execution.cancel()
    return execution.task


def execution_is_active(stream_id: str) -> bool:
    execution = _active.get(stream_id)
    return execution is not None and not execution.task.done()


async def reconcile_capability_checkpoint(*, session, snapshot, instruction, auth) -> ToolRoundCheckpoint | None:
    """Resolve a saved draft/new-table receipt, never repeat its action.

    Read-only with respect to the artifact: never calls production, promotes
    review, or substitutes another file merely because its title matches.
    A proven queued/running table retains its existing awaiting phase until
    its durable worker finishes; it does not block the recovery sweep.
    """
    from sqlalchemy import select

    from cyrenza.db import get_redis
    from cyrenza.models import ArtifactRow, TabularRunRow, TabularTableRow
    from cyrenza.pipeline._tool_execution import (
        _model_tool_result_content,
        _settle_tabular_result,
        _truncate_tool_result,
    )
    from cyrenza.pipeline.presentation import normalize_assistant_document
    from cyrenza.pipeline.stream import TOOL_RESULT_MAX_CHARS
    from cyrenza.security.derived_access import evidence_references
    from cyrenza.tools.base import ToolContext, ToolResult

    metadata = instruction.metadata_ or {}
    if metadata.get("restart_blocked"):
        return None
    try:
        pending = ToolRoundCheckpoint.model_validate(metadata.get("restart_checkpoint"))
    except ValueError:
        return None
    families = {'awaiting_draft_receipt': 'professional_production', 'awaiting_tabular_receipt': 'tabular'}
    if pending.phase not in families or pending.version != 1 or pending.text != snapshot.content:
        return None
    unresolved = [call for call in pending.tool_calls if "result_content" not in call]
    if len(unresolved) != 1 or unresolved[0] is not pending.tool_calls[-1]:
        return None
    call = unresolved[0]
    if call.get("name") != families[pending.phase]:
        return None
    prior = pending.tool_calls[:-1]
    observed_calls = snapshot.tool_calls or []
    if not observed_calls or observed_calls[:-1] != prior:
        return None
    observed = observed_calls[-1]
    if any(observed.get(key) != call.get(key) for key in ("id", "name", "input")):
        return None
    # The ordinary result snapshot can commit before the provider-message
    # checkpoint. Reconcile that same action too, but never overwrite a failed,
    # truncated or different recorded result with a convenient receipt.
    if observed != call and (
        "result_content" not in observed or observed.get("result_is_error") is not False
        or observed.get("result_truncated")
    ):
        return None
    if pending.basis != await continuation_basis(session=session, auth=auth, tool_calls=prior):
        return None
    if pending.phase == 'awaiting_tabular_receipt':
        # Only an originally new table with a committed dispatch receipt
        # qualifies. A title match or an unknown action is not proof.
        if (call.get('input') or {}).get('tabular_id') or observed.get('result_is_error') is not False:
            return None
        try:
            data = json.loads(observed.get('result_content') or '')
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get('execution'), dict):
            return None
        run = await session.get(TabularRunRow, data['execution'].get('run_id'), populate_existing=True)
        table = await session.get(TabularTableRow, data.get('tabular_id'), populate_existing=True)
        if (run is None or table is None or run.tenant_id != auth.tenant_id or table.tenant_id != auth.tenant_id
                or run.tabular_id != table.id or run.status not in {'queued', 'running', 'completed'} or run.failed_cells
                or run.created_by_user_id != auth.user_id or table.created_by_user_id != auth.user_id
                or table.workspace_id != (metadata.get('restart_request') or {}).get('workspace_id')
                or run.idempotency_key != f'assistant:{snapshot.message_id}:{table.version}'):
            return None
        from cyrenza.security.tabular_access import require_tabular_access

        await require_tabular_access(tabular_id=table.id, auth=auth, session=session,
                                     min_role='editor', require_mutable=True)
        if run.status in {'queued', 'running'}:
            from datetime import UTC, datetime

            expiry = run.lease_expires_at
            if expiry is not None and expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=UTC)
            if run.attempt_count >= run.max_attempts and (
                    run.status == 'queued' or expiry is None or expiry <= datetime.now(UTC)):
                return None  # no authorized worker attempt remains to await
            # The existing Tabular recovery loop owns this run and its lease.
            # Preserve the stream while it is pending; do not invoke another
            # action, await its completion here or spend a restart attempt.
            return pending
        result = await _settle_tabular_result(ToolResult.success(data), ToolContext(
            tenant_id=auth.tenant_id, user_id=auth.user_id, workspace_id=table.workspace_id,
            tenant_role=auth.role, db=session, redis=get_redis(), enforce_authorization=True))
        if result.is_error:
            return None
        call.update(observed)
        content = result.to_content_string()
        if len(content.encode()) > 256 * 1024:
            return None
        call.update({'result_content': content, 'result_truncated': False,
            'result_full_size_bytes': len(content.encode()), 'presentation': result.presentation,
            '_authorization_references': sorted(set(evidence_references(result.data)))})
        pending.messages.append({'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': call['id'],
            'content': _truncate_tool_result(_model_tool_result_content(result, 'tabular'), TOOL_RESULT_MAX_CHARS), 'is_error': False}]})
        from cyrenza.pipeline.stream import _compact_tool_result_for_turn_log

        pending.turn_results.setdefault('tabular', []).extend(_compact_tool_result_for_turn_log('tabular', result.data))
        pending.phase, pending.reconciled_call_ids = 'ready', [call['id']]
        pending.basis = await continuation_basis(session=session, auth=auth, tool_calls=pending.tool_calls)
        await save_tool_round_checkpoint(session=session, stream_id=snapshot.stream_id, auth=auth, checkpoint=pending)
        return pending
    artifacts = (await session.scalars(select(ArtifactRow).where(
        ArtifactRow.tenant_id == auth.tenant_id, ArtifactRow.workspace_id == (metadata.get("restart_request") or {}).get("workspace_id"),
        ArtifactRow.conversation_id == snapshot.conversation_id, ArtifactRow.message_id == snapshot.message_id,
        ArtifactRow.metadata_["assistant_effect_receipt"]["tool_use_id"].as_string() == call.get("id"),
    ).limit(2))).all()
    if len(artifacts) != 1:
        return None
    artifact = artifacts[0]
    receipt = (artifact.metadata_ or {}).get("assistant_effect_receipt") or {}
    expected_hash = hashlib.sha256(json.dumps(call.get("input") or {}, sort_keys=True).encode()).hexdigest()
    if receipt.get("request_hash") != expected_hash or receipt.get("message_id") != snapshot.message_id or receipt.get("conversation_id") != snapshot.conversation_id:
        return None
    data = receipt.get("result")
    if not isinstance(data, dict) or data.get("artifact_id") != artifact.id or data.get("material_state") != "conversation_working_material":
        return None
    basis = await continuation_basis(session=session, auth=auth, tool_calls=[{"artifact":{"artifact_id":artifact.id}}])
    if basis != receipt.get("basis"):
        return None
    result = ToolResult.success(data)
    content = result.to_content_string()
    if len(content.encode()) > 256 * 1024:
        return None
    if "result_content" in observed and observed["result_content"] != content:
        return None
    document = normalize_assistant_document(data)
    if not document:
        return None
    call.update({"result_content":content, "result_is_error":False, "result_truncated":False,
                 "result_full_size_bytes":len(content.encode()), "artifact":document,
                 "_authorization_references":sorted(set(evidence_references(data)))})
    pending.messages.append({"role":"user", "content":[{"type":"tool_result", "tool_use_id":call["id"],
                                                             "content":_truncate_tool_result(_model_tool_result_content(result, "professional_production"), TOOL_RESULT_MAX_CHARS), "is_error":False}]})
    pending.phase = "ready"
    pending.reconciled_call_ids = [call["id"]]
    pending.basis = await continuation_basis(session=session, auth=auth, tool_calls=pending.tool_calls)
    await save_tool_round_checkpoint(session=session, stream_id=snapshot.stream_id, auth=auth, checkpoint=pending)
    return pending


async def restart_saved_turn(*, session, factory, stream_id: str) -> bool:
    """Restart an untouched instruction or a fully checkpointed tool round.

    Called while the recovery sweep owns the turn's connection lock. Work with
    uncertain effects or uncheckpointed prose is deliberately ineligible.
    """
    from dataclasses import asdict
    from datetime import UTC, datetime

    from fastapi import HTTPException
    from sqlalchemy import func, select

    from cyrenza.agents.registry import get_registry
    from cyrenza.app_utils import require_workspace_member
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.config import get_settings
    from cyrenza.db import get_redis
    from cyrenza.models import ChatRequest, ConversationRow, MessageRow, StreamingMessageSnapshotRow, UserRow
    from cyrenza.routers.conversations import _owned_conversation_or_404
    from cyrenza.security.purge_lock import require_account_write_access

    snapshot = await session.get(StreamingMessageSnapshotRow, stream_id)
    if snapshot is None or snapshot.status != "streaming":
        return False
    conversation = await session.get(ConversationRow, snapshot.conversation_id)
    user = await session.get(UserRow, snapshot.user_id)
    if conversation is None or user is None or user.tenant_id != snapshot.tenant_id or user.status != "active":
        return False
    instruction = await session.scalar(select(MessageRow).where(
        MessageRow.conversation_id == conversation.id, MessageRow.tenant_id == snapshot.tenant_id,
        MessageRow.role == "user", MessageRow.metadata_["stream_id"].as_string() == stream_id,
    ))
    if instruction is None:
        return False
    metadata = dict(instruction.metadata_ or {})
    checkpoint = completed_round_checkpoint(metadata, snapshot)
    pending_receipt = isinstance(metadata.get("restart_checkpoint"), dict) and metadata["restart_checkpoint"].get("phase") in {'awaiting_draft_receipt', 'awaiting_tabular_receipt'}
    request_data = metadata.get("restart_request")
    attempts = int(metadata.get("restart_attempts") or 0)
    if not request_data or attempts >= 2 or metadata.get("restart_blocked"):
        return False
    if checkpoint is None and not pending_receipt and (snapshot.content or snapshot.tool_calls or metadata.get("restart_has_public_output")):
        return False
    original_role = metadata.get("restart_role")
    if original_role != user.role:
        # A restart may not silently inherit newly granted authority or carry
        # authority that has since been removed. Ask again under the new role.
        return False
    started_at = snapshot.started_at
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    remaining = get_settings().streaming_timeout_seconds - (datetime.now(UTC) - started_at).total_seconds()
    if remaining <= 0:
        return False
    if await session.scalar(select(MessageRow.id).where(
        MessageRow.conversation_id == conversation.id, MessageRow.sequence > instruction.sequence,
    ).limit(1)):
        return False
    try:
        body = ChatRequest.model_validate(request_data)
        registry = get_registry()
        redis = get_redis()
        if (body.conversation_id != conversation.id or body.workspace_id != conversation.workspace_id
            or body.collection_id != conversation.collection_id or body.choice_response):
            return False
        auth = AuthContext(user_id=user.id, tenant_id=user.tenant_id, role=user.role, email=user.email)
        await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
        await _owned_conversation_or_404(conversation.id, auth, session)
        await require_workspace_member(body.workspace_id, auth, session, min_role="editor")
        if pending_receipt:
            checkpoint = await reconcile_capability_checkpoint(session=session, snapshot=snapshot, instruction=instruction, auth=auth)
            if checkpoint is None:
                return False
            metadata = dict(instruction.metadata_ or {})
        basis_calls = (checkpoint.tool_calls[:-1] if checkpoint and checkpoint.phase == 'awaiting_tabular_receipt'
                       else checkpoint.tool_calls if checkpoint else [])
        if checkpoint and checkpoint.basis != await continuation_basis(session=session, auth=auth, tool_calls=basis_calls):
            return False
    except (AssertionError, ValueError, PermissionError, HTTPException):
        return False

    # Resume the original admitted slot, never double-count a dead process's
    # reservation. Unknown/expired accounting cannot authorize automatic work.
    counter_key = f"cyrenza:stream:{auth.tenant_id}"
    if metadata.get("restart_slot_reserved") is not True:
        return False
    try:
        count = int(await redis.get(counter_key) or 0)
        ttl = int(await redis.ttl(counter_key))
    # rationale: automatic work does not bypass unavailable concurrency control.
    except Exception:
        return False
    if count <= 0 or ttl <= 0:
        return False
    remaining = min(remaining, ttl)
    if checkpoint and checkpoint.phase == 'awaiting_tabular_receipt':
        # Still authorized within the original time/concurrency budget. The
        # scanner will revisit the SAME receipt after normal worker recovery.
        # No manufactured progress timestamp, new reservation or model call.
        return True

    restart = {"instruction_id": instruction.id, "sequence": instruction.sequence,
               "message_id": snapshot.message_id, "remaining_seconds": remaining}
    if checkpoint:
        from cyrenza.security.derived_access import evidence_references

        restart["authorization_references"] = sorted(set(evidence_references(checkpoint.tool_calls)))
    metadata["restart_attempts"] = attempts + 1
    instruction.metadata_ = metadata
    snapshot.updated_at = func.now()
    await session.commit()
    saved_auth = asdict(auth)

    async def produce():
        from cyrenza.pipeline.stream import run_pipeline
        from cyrenza.pipeline.stream_persistence import mark_snapshot_interrupted

        try:
            async with aclosing(produce_stream(
                body=body, auth=AuthContext(**saved_auth), registry=registry,
                worker_factory=factory, reader_factory=factory, redis=redis,
                stream_id=stream_id, pipeline=run_pipeline, restart=restart, slot_reserved=True,
            )) as stream:
                async for frame in stream:
                    yield frame
        except StreamOwnershipLostError:
            raise
        # rationale: failed restart admission must become explicit interruption,
        # not an endless stale-loop retry; writes remain execution-lock fenced.
        except Exception:
            async with owned_stream_session(factory=factory, tenant_id=auth.tenant_id, stream_id=stream_id) as writer:
                await mark_snapshot_interrupted(session=writer, stream_id=stream_id)
                await writer.commit()
            raise
        finally:
            await redis.decr(counter_key)

    # No user prompt or extra work identity is created by this dispatch.
    def dispatch():
        execution = StreamExecution(stream_id=stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id, source=produce)
        execution._attached = False

    # The recovery caller releases its lock explicitly before invoking this
    # callback; do not race a process-local sleep against database ownership.
    session.info["restart_dispatch"] = dispatch
    return True
