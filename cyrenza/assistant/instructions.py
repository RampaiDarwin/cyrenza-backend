"""One instruction-admission boundary, independent of a browser transport.

External transports must authenticate and resolve an existing firm member before
calling this module. A sender string, email domain or quoted thread is not an
AuthContext. This module never provisions identities or selects a browser folder.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_utils import log_activity, require_workspace_member
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import (
    AssistantTabularContext,
    ChatRequest,
    ConversationRow,
    ProfessionalWorkContext,
    WorkspaceRow,
)
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.prompt_guard import detect_injection_attempt, sanitize_user_input


async def instruction_for_actor(
    *, message: str, auth: AuthContext, session,
    conversation_id: str | None = None, vault_file_ids: list[str] | None = None,
) -> ChatRequest:
    """Resolve existing private storage without exposing a workspace operation.

    A verified follow-up restores only its exact owned conversation. New work
    stays unbound: no inferred Collection, Deal or browser focus. Provisioning
    remains the identity system's responsibility, never email intake's.
    """
    from cyrenza.security.purge_lock import require_account_write_access

    try:
        await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    if conversation_id is not None:
        conversation = await session.get(ConversationRow, conversation_id, populate_existing=True)
        if (conversation is None or conversation.tenant_id != auth.tenant_id
                or conversation.user_id != auth.user_id or conversation.status != "active"):
            raise HTTPException(404, "Conversation not found")
        workspace_id = conversation.workspace_id
        account = await session.get(WorkspaceRow, workspace_id, populate_existing=True)
        if (account is None or account.tenant_id != auth.tenant_id
                or not account.is_active):
            raise HTTPException(404, "Account storage not found")
    else:
        accounts = (await session.scalars(select(WorkspaceRow.id).where(
            WorkspaceRow.tenant_id == auth.tenant_id, WorkspaceRow.owner_id == auth.user_id,
            WorkspaceRow.is_personal.is_(True), WorkspaceRow.is_active.is_(True),
        ).limit(2))).all()
        if len(accounts) != 1:
            raise HTTPException(409, "Account storage is unavailable or ambiguous")
        workspace_id = accounts[0]
    return ChatRequest(message=message, workspace_id=workspace_id, deal_id=None,
        conversation_id=conversation_id, vault_file_ids=list(vault_file_ids or []), stream=False)


async def admit_instruction(body: ChatRequest, *, auth: AuthContext, session) -> tuple[ChatRequest, bool]:
    """Apply the same context, evidence and authority rules for every entrance."""
    if auth.principal_type == "api_key":
        from cyrenza.security.api_key_authorization import authorize_api_key_request

        authorize_api_key_request(scopes=auth.scopes or [], method="POST", path="/v1/chat/completions")
    if body.native_contexts:
        from cyrenza.assistant.native import resolve_native_inputs

        if body.collection_id is not None:
            raise HTTPException(422, "An external native instruction cannot inherit browser Collection selection")
        body = await resolve_native_inputs(body=body, auth=auth, session=session)
    tabular_context_was_supplied = "tabular_context" in body.model_fields_set
    conversation_for_focus = None

    if body.workspace_id:
        # Chat completions create messages + artifacts in the workspace —
        # require EDITOR (above VIEWER read-only). Tenant admins bypass.
        await require_workspace_member(
            body.workspace_id, auth, session, min_role="editor",
        )
        account = await session.get(WorkspaceRow, body.workspace_id, populate_existing=True)
        if account is None or not account.is_active:
            raise HTTPException(404, "Account storage not found")

        if body.conversation_id:
            from cyrenza.models import ConversationRow

            conversation = await session.get(
                ConversationRow, body.conversation_id, populate_existing=True,
            )
            if conversation is not None:
                conversation_for_focus = conversation
                if (
                    conversation.tenant_id != auth.tenant_id
                    or conversation.workspace_id != body.workspace_id
                    or conversation.user_id != auth.user_id
                    or conversation.status != "active"
                ):
                    raise HTTPException(404, "Conversation not found")
                from cyrenza.security.derived_access import require_conversation_evidence_access

                await require_conversation_evidence_access(conversation=conversation, auth=auth, session=session)
                from cyrenza.models import MessageRow

                pending = await session.scalar(select(MessageRow).where(
                    MessageRow.tenant_id == auth.tenant_id, MessageRow.conversation_id == conversation.id,
                    MessageRow.role == "user",
                    MessageRow.metadata_["email_intake"]["state"].as_string().in_(["waiting", "ready", "dispatched"]),
                ).limit(1))
                if pending and (body._email_origin is None or body._email_origin["receipt_key"] != pending.idempotency_key):
                    raise HTTPException(409, "An accepted email instruction is still in progress in this conversation")
                if (
                    body.deal_id is not None
                    and conversation.deal_id != body.deal_id
                ):
                    raise HTTPException(
                        409,
                        "Conversation is already linked to a different deal",
                    )
                if body.deal_id is None and conversation.deal_id is not None:
                    body = body.model_copy(
                        update={"deal_id": conversation.deal_id},
                    )
                if body.collection_id is not None and conversation.collection_id != body.collection_id:
                    raise HTTPException(409, "Conversation belongs to a different Collection")
                if body.collection_id is None and conversation.collection_id is not None:
                    body = body.model_copy(update={"collection_id": conversation.collection_id})

                conversation_metadata = dict(conversation.metadata_ or {})
                if (
                    not tabular_context_was_supplied
                    and body.tabular_context is None
                ):
                    remembered_context = conversation_metadata.get(
                        "active_tabular_context",
                    )
                    if remembered_context:
                        try:
                            body = body.model_copy(update={
                                "tabular_context": (
                                    AssistantTabularContext.model_validate(
                                        remembered_context,
                                    )
                                ),
                            })
                        except ValueError:
                            # A stale or pre-contract conversation focus must
                            # not poison the next turn.  The frontend can set a
                            # fresh context from the current route.
                            conversation_metadata.pop(
                                "active_tabular_context", None,
                            )
                            conversation.metadata_ = conversation_metadata
                            await session.flush()

        if body.collection_id:
            from cyrenza.collections import add_collection_files, require_collection

            collection = await require_collection(body.collection_id, auth=auth, session=session,
                                                  workspace_id=body.workspace_id, min_role="editor")
            if collection.deal_id:
                if body.deal_id is not None and body.deal_id != collection.deal_id:
                    raise HTTPException(409, "Selected Deal differs from the Collection")
                body = body.model_copy(update={"deal_id": collection.deal_id})
            if body.inline_files or body.context.get("inline_files"):
                raise HTTPException(422, "Files in a Collection must be uploaded to durable storage before sending")
            selected_files = list(body.vault_file_ids)
            if body.vault_folder_ids:
                from cyrenza.vault.resolver import resolve_folder_to_file_ids

                selected_files.extend(await resolve_folder_to_file_ids(
                    folder_ids=body.vault_folder_ids, tenant_id=auth.tenant_id,
                    workspace_id=body.workspace_id, db=session, auth=auth,
                ))
            if selected_files:
                from cyrenza.security.purge_lock import require_account_write_access

                await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
                await add_collection_files(collection=collection, file_ids=selected_files, auth=auth, session=session)
                await session.commit()

        # Resolve this *after* conversation focus inheritance. A Deal that was
        # accessible when a conversation began may later be placed behind an
        # ethical wall; resuming that conversation must not preserve stale
        # authority.
        if body.deal_id:
            await require_deal_access(
                deal_id=body.deal_id,
                auth=auth,
                session=session,
                min_role="viewer",
                allow_shared_read=True,
            )

        if body.tabular_context is not None:
            await _validate_tabular_context(body, auth, session)

        if conversation_for_focus is not None and tabular_context_was_supplied:
            conversation_metadata = dict(conversation_for_focus.metadata_ or {})
            if body.tabular_context is None:
                conversation_metadata.pop("active_tabular_context", None)
            else:
                conversation_metadata["active_tabular_context"] = (
                    body.tabular_context.model_dump(mode="json")
                )
            conversation_for_focus.metadata_ = conversation_metadata
            await session.commit()

    # PR-I2: prompt-injection guard. Sanitises delimiter-like sequences
    # in the user message and audits any pattern hit. Defense-in-depth —
    # the request still runs; the warning surfaces on the SSE stream
    # (streaming path) and in the activity log (both paths).
    original_message = body.message or ""
    injection_detected = detect_injection_attempt(original_message)
    sanitized_message = sanitize_user_input(original_message)
    if sanitized_message != original_message:
        body = body.model_copy(update={"message": sanitized_message})
    if injection_detected:
        await log_activity(
            auth, "prompt_injection_detected", "chat_message",
            resource_id=body.conversation_id,
            details={
                "preview": original_message[:200],
                "length": len(original_message),
            },
            db=session,
        )
    return body, injection_detected


async def execute_instruction(
    *, request: ChatRequest, auth: AuthContext, registry: AgentRegistry, db, redis_factory,
):
    """Run the existing Assistant with no HTTP Request or web UI dependency.

    This is not an email receiver or a second durable engine. Delivery and
    original execution/recovery budgets retain their own existing boundaries.
    """
    from cyrenza.pipeline.stream import run_pipeline_sync

    request, _ = await admit_instruction(request, auth=auth, session=db)
    if request._email_origin is not None:
        from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

        from cyrenza.config import get_settings
        from cyrenza.db import TenantWorkerSession
        from cyrenza.pipeline.stream import run_pipeline
        from cyrenza.pipeline.stream_execution import produce_stream

        # Use the same owned producer, concurrency reservation, snapshots and
        # checkpoint recovery as the browser—not request-owned mail execution.
        await db.commit()
        bind = db.bind.engine if isinstance(db.bind, AsyncConnection) else db.bind
        factory = async_sessionmaker(bind, expire_on_commit=False,
            class_=TenantWorkerSession if db.get_bind().dialect.name == "postgresql" else AsyncSession)
        redis = redis_factory()
        counter = f"cyrenza:stream:{auth.tenant_id}"
        settings = get_settings()
        count = 0
        try:
            count = int(await redis.incr(counter))
            await redis.expire(counter, int(settings.streaming_timeout_seconds) + 30)
        # rationale: no unavailable concurrency ledger may authorize unattended
        # production; the accepted receipt remains ready for bounded recovery.
        except Exception as exc:
            if count:
                try:
                    await redis.decr(counter)
                # rationale: a failed ledger release may not authorize work or
                # hide the original coordination failure; recovery stays closed.
                except Exception:
                    pass
            raise HTTPException(503, "Assistant execution coordination is unavailable") from exc
        if count > settings.max_concurrent_streams_per_tenant:
            await redis.decr(counter)
            raise HTTPException(429, "The firm's current Assistant capacity is in use")
        try:
            return await run_pipeline_sync(request=request, auth=auth, registry=registry, db=db, redis=redis,
                public_stream=produce_stream(body=request, auth=auth, registry=registry,
                    worker_factory=factory, reader_factory=factory, redis=redis,
                    stream_id=request._email_origin["receipt_key"], pipeline=run_pipeline, slot_reserved=True))
        finally:
            await redis.decr(counter)
    return await run_pipeline_sync(request=request, auth=auth, registry=registry, db=db, redis=redis_factory())


async def _validate_tabular_context(
    body: ChatRequest,
    auth: AuthContext,
    session,
) -> None:
    """Resolve public table focus into private production authority."""
    from sqlalchemy import func, select

    from cyrenza.models import (
        ProfessionalWorkSelection,
        TabularCellRow,
        TabularColumnRow,
        TabularSubjectRow,
    )
    from cyrenza.security.tabular_access import require_tabular_access

    context = body.tabular_context
    assert context is not None
    access = await require_tabular_access(
        tabular_id=context.tabular_id,
        auth=auth,
        session=session,
        min_role="editor",
        expected_deal_id=body.deal_id if body.deal_id is not None else None,
    )
    if access.work.workspace_id != body.workspace_id:
        raise HTTPException(404, "Tabular result not found")

    if context.selection is not None:
        selected_ids = set(context.selection.ids)
        if len(selected_ids) != len(context.selection.ids):
            raise HTTPException(422, "Selected records must be unique")
        selection_id = {
            "tabular_cell": TabularCellRow.id,
            "tabular_row": TabularSubjectRow.id,
            "tabular_column": TabularColumnRow.id,
        }[context.selection.kind]
        selection_tenant_id = {
            "tabular_cell": TabularCellRow.tenant_id,
            "tabular_row": TabularSubjectRow.tenant_id,
            "tabular_column": TabularColumnRow.tenant_id,
        }[context.selection.kind]
        selection_tabular_id = {
            "tabular_cell": TabularCellRow.tabular_id,
            "tabular_row": TabularSubjectRow.tabular_id,
            "tabular_column": TabularColumnRow.tabular_id,
        }[context.selection.kind]
        selected_count = int(
            await session.scalar(
                select(func.count(selection_id)).where(
                    selection_tenant_id == auth.tenant_id,
                    selection_tabular_id == access.review.id,
                    selection_id.in_(selected_ids),
                )
            )
            or 0
        )
        if selected_count != len(selected_ids):
            raise HTTPException(404, "Selected Tabular records not found")

    body._execution_context = ProfessionalWorkContext(
        professional_work_id=access.work.id,
        surface="tabular",
        component_id=access.review.id,
        selection=(
            ProfessionalWorkSelection.model_validate(
                context.selection.model_dump(mode="json"),
            )
            if context.selection is not None
            else None
        ),
    )
