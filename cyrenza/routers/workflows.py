"""
Workflows API — saved, parameterized procedures users can re-run.

A Workflow is a durable, named way of doing a specific piece of professional
work the way YOU do it. It carries four pieces of institutional knowledge
(golden examples, reference docs, house rules, output template) that make
every run match your firm's voice.

This module exposes 8 endpoints. Slice 1+2 ships save-from-conversation +
the run path + the four CRUD endpoints together; the trust surface, sharing,
natural language authoring, and scheduling are future slices.

See `.claude/plans/wise-booping-beacon.md` for the full design doc.

Endpoints:
  POST   /v1/workflows/save-from-conversation   create from a chat turn
  GET    /v1/workflows                          list (workspace-scoped)
  GET    /v1/workflows/{id}                     detail + current revision + recent runs
  PATCH  /v1/workflows/{id}                     update name/desc OR spec
  DELETE /v1/workflows/{id}                     soft delete (status=archived)
  POST   /v1/workflows/{id}/run                 execute against new inputs
  GET    /v1/workflows/{id}/runs                paginated run history
  GET    /v1/workflows/{id}/runs/{run_id}       one run's detail
"""
from __future__ import annotations

import structlog
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import (
    ConversationRow,
    GoldenExample,
    MessageRow,
    WorkflowInputShape,
    WorkflowRevisionRow,
    WorkflowRow,
    WorkflowSpec,
)
# Module-level import so tests can patch `cyrenza.routers.workflows.run_pipeline_sync`
from cyrenza.pipeline.stream import run_pipeline_sync
from cyrenza.app_utils import log_activity
from cyrenza.security.prompt_guard import (
    detect_injection_attempt,
    sanitize_user_input,
)

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["workflows"])


# ---------------------------------------------------------------------------
# Request/response models
# ---------------------------------------------------------------------------


class SaveFromConversationRequest(BaseModel):
    """Body for POST /v1/workflows/save-from-conversation.

    `message_id` is optional — when omitted we use the latest completed
    assistant message in the conversation. Useful for the common case
    where the user just finished a successful turn and clicks "Save."
    """
    conversation_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field("", max_length=2000)
    message_id: str | None = None
    icon: str | None = Field(None, max_length=50)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _load_conversation_for_save(
    conversation_id: str,
    tenant_id: str,
    session,
) -> ConversationRow:
    """Load a conversation with tenant isolation. Raises 404 on miss."""
    conv = await session.get(ConversationRow, conversation_id)
    if not conv or conv.tenant_id != tenant_id:
        raise HTTPException(404, "Conversation not found")
    return conv


async def _find_save_target_messages(
    conversation_id: str,
    tenant_id: str,
    target_message_id: str | None,
    session,
) -> tuple[MessageRow, MessageRow]:
    """
    Resolve the (user_msg, assistant_msg) pair to capture into the workflow.

    If `target_message_id` is provided, find that assistant message and the
    user message immediately before it. Otherwise use the latest completed
    assistant message in the conversation.

    Raises HTTPException with appropriate status codes for the documented
    edge cases (no assistant message, empty user message, target is wrong
    type, etc.).
    """
    stmt = (
        select(MessageRow)
        .where(
            MessageRow.conversation_id == conversation_id,
            MessageRow.tenant_id == tenant_id,
        )
        .order_by(MessageRow.sequence)
    )
    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        raise HTTPException(
            422,
            "Conversation has no messages — nothing to save as a workflow",
        )

    # Find the target assistant message
    assistant_msg: MessageRow | None = None
    if target_message_id:
        for m in rows:
            if m.id == target_message_id:
                if m.role != "assistant":
                    raise HTTPException(
                        422,
                        "Target message is not an assistant response",
                    )
                assistant_msg = m
                break
        if assistant_msg is None:
            raise HTTPException(404, "Target message not found in conversation")
    else:
        # Latest assistant message with non-empty content
        for m in reversed(rows):
            if m.role == "assistant" and (m.content or "").strip():
                assistant_msg = m
                break
        if assistant_msg is None:
            raise HTTPException(
                422,
                "Conversation has no completed assistant turn to save",
            )

    # Find the user message immediately before the assistant message
    user_msg: MessageRow | None = None
    for m in reversed(rows):
        if m.sequence < assistant_msg.sequence and m.role == "user":
            user_msg = m
            break
    if user_msg is None:
        raise HTTPException(
            422,
            "No user message found before the target assistant message",
        )
    if not (user_msg.content or "").strip():
        raise HTTPException(422, "Source user message has no content")

    return user_msg, assistant_msg


async def _find_execution_plan_for_conversation(
    conversation_id: str,
    tenant_id: str,
    session,
) -> dict | None:
    """
    Look up the orchestration plan that ran for this conversation, if any.

    Returns a dict with the frozen phases + complexity_score, or None if
    the conversation didn't use orchestration. Tenant-isolated lookup.
    """
    from cyrenza.models import ExecutionPlanRow

    try:
        stmt = (
            select(ExecutionPlanRow)
            .where(
                ExecutionPlanRow.conversation_id == conversation_id,
                ExecutionPlanRow.tenant_id == tenant_id,
            )
            .limit(1)
        )
        plan_row = (await session.execute(stmt)).scalar_one_or_none()
        if plan_row is None:
            return None
        return {
            "phases_json": plan_row.phases_json,
            "complexity_score": plan_row.complexity_score,
        }
    # rationale: router-level guard; degrade to typed error response rather than 500
    except Exception as e:
        logger.warning(
            "save_workflow_execution_plan_lookup_failed",
            error=str(e)[:200],
            conversation_id=conversation_id,
        )
        return None


def _build_workflow_spec(
    user_msg: MessageRow,
    assistant_msg: MessageRow,
    conv: ConversationRow,
    execution_plan: dict | None,
) -> WorkflowSpec:
    """
    Construct a WorkflowSpec from a captured (user, assistant) message pair.

    The first golden example is auto-populated from the source conversation
    (the captured pair becomes the first few-shot). All other knowledge
    slots start empty; the user fills them in over time via PATCH.
    """
    attachments = user_msg.attachments or {}

    input_shape = WorkflowInputShape(
        vault_file_ids=list(attachments.get("vault_file_ids") or []),
        vault_folder_ids=list(attachments.get("vault_folder_ids") or []),
        inline_files_meta=[
            {
                "filename": f.get("filename", ""),
                "content_type": f.get("content_type", ""),
            }
            for f in (attachments.get("inline_files") or [])
            if isinstance(f, dict)
        ],
        context_keys=[],
    )

    if not conv.agent_id:
        raise HTTPException(
            422,
            "Conversation has no agent_id — workflows require an agent",
        )

    return WorkflowSpec(
        intent=user_msg.content,
        agent_id=conv.agent_id,
        model_override=assistant_msg.model,
        execution_phases=(
            execution_plan["phases_json"] if execution_plan else None
        ),
        complexity_score=(
            execution_plan["complexity_score"] if execution_plan else None
        ),
        input_shape=input_shape,
        golden_examples=[
            GoldenExample(
                input=user_msg.content,
                output=assistant_msg.content,
            ),
        ],
        reference_document_ids=[],
        house_rules="",
        output_template_id=None,
    )


# ---------------------------------------------------------------------------
# Slice 1: save-from-conversation + CRUD (implemented in Commit B/D)
# ---------------------------------------------------------------------------


@router.post("/workflows/save-from-conversation", status_code=201)
async def save_workflow_from_conversation(
    body: SaveFromConversationRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    Create a workflow from a successful chat conversation turn.

    The user clicks "Save as workflow" at the end of a chat conversation.
    This endpoint reads the source conversation, finds the user message and
    the assistant message that completed the turn, pulls the orchestration
    plan if one ran, and persists the result as a Workflow + revision 1.

    The first golden example is auto-populated from the source conversation
    (input = user message, output = assistant message). All other knowledge
    slots start empty; the user fills them in over time via PATCH.

    Tenant isolation: enforced at conversation load. A user can't save from
    a conversation in a different tenant. The workflow inherits the source
    conversation's workspace_id.
    """
    # 1. Load source conversation (tenant-isolated, 404 on cross-tenant)
    conv = await _load_conversation_for_save(
        body.conversation_id, auth.tenant_id, session,
    )

    # 2. Find target (user_msg, assistant_msg) pair
    user_msg, assistant_msg = await _find_save_target_messages(
        conversation_id=body.conversation_id,
        tenant_id=auth.tenant_id,
        target_message_id=body.message_id,
        session=session,
    )

    # 3. Look up the orchestration plan if one ran (None if standard agentic loop)
    execution_plan = await _find_execution_plan_for_conversation(
        conversation_id=body.conversation_id,
        tenant_id=auth.tenant_id,
        session=session,
    )

    # 4. Build the spec and validate
    spec = _build_workflow_spec(
        user_msg=user_msg,
        assistant_msg=assistant_msg,
        conv=conv,
        execution_plan=execution_plan,
    )

    # 5. Persist WorkflowRow + revision 1 in one transaction
    workflow = WorkflowRow(
        tenant_id=auth.tenant_id,
        workspace_id=conv.workspace_id,
        created_by=auth.user_id,
        name=body.name.strip(),
        description=body.description.strip(),
        icon=body.icon,
        status="active",
        source_conversation_id=conv.id,
    )
    session.add(workflow)
    await session.flush()  # populate workflow.id

    revision = WorkflowRevisionRow(
        workflow_id=workflow.id,
        revision_number=1,
        created_by=auth.user_id,
        change_note="Saved from conversation",
        spec=spec.model_dump(),
    )
    session.add(revision)
    await session.flush()  # populate revision.id

    workflow.current_revision_id = revision.id
    await session.commit()

    logger.info(
        "workflow_saved_from_conversation",
        workflow_id=workflow.id,
        revision_id=revision.id,
        source_conversation_id=conv.id,
        tenant_id=auth.tenant_id,
        agent_id=spec.agent_id,
        has_orchestration=execution_plan is not None,
    )
    await log_activity(auth, "workflow.saved", "workflow", workflow.id, {
        "agent_id": spec.agent_id,
        "source_conversation_id": conv.id,
        "revision_number": 1,
    }, db=session)

    return {
        "workflow_id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "status": workflow.status,
        "workspace_id": workflow.workspace_id,
        "current_revision_id": workflow.current_revision_id,
        "source_conversation_id": workflow.source_conversation_id,
        "created_at": workflow.created_at,
        "current_revision": {
            "id": revision.id,
            "revision_number": revision.revision_number,
            "created_at": revision.created_at,
            "change_note": revision.change_note,
            "spec": revision.spec,
        },
    }


@router.get("/workflows")
async def list_workflows(
    workspace_id: str | None = Query(None),
    status: str = Query("active"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List workflows visible to the user, optionally filtered by workspace.

    Sorted by `last_run_at` descending (most recently used first) so the
    professional worker's "shelf order" reflects what they actually use.
    """
    stmt = (
        select(WorkflowRow)
        .where(WorkflowRow.tenant_id == auth.tenant_id)
        .where(WorkflowRow.status == status)
    )
    if workspace_id:
        stmt = stmt.where(WorkflowRow.workspace_id == workspace_id)
    stmt = (
        stmt.order_by(
            WorkflowRow.last_run_at.desc().nullslast(),
            WorkflowRow.created_at.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()

    return {
        "workflows": [
            {
                "workflow_id": w.id,
                "name": w.name,
                "description": w.description,
                "icon": w.icon,
                "status": w.status,
                "workspace_id": w.workspace_id,
                "current_revision_id": w.current_revision_id,
                "run_count": w.run_count,
                "last_run_at": w.last_run_at,
                "created_at": w.created_at,
            }
            for w in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.get("/workflows/{workflow_id}")
async def get_workflow_detail(
    workflow_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Get workflow detail: workflow + current revision spec + last 10 runs."""
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    revision = None
    if workflow.current_revision_id:
        revision = await session.get(WorkflowRevisionRow, workflow.current_revision_id)

    # Last 10 runs (most recent first)
    from cyrenza.models import WorkflowRunRow
    recent_runs_stmt = (
        select(WorkflowRunRow)
        .where(WorkflowRunRow.workflow_id == workflow_id)
        .order_by(WorkflowRunRow.created_at.desc())
        .limit(10)
    )
    recent_runs = (await session.execute(recent_runs_stmt)).scalars().all()

    return {
        "workflow_id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "icon": workflow.icon,
        "status": workflow.status,
        "workspace_id": workflow.workspace_id,
        "source_conversation_id": workflow.source_conversation_id,
        "run_count": workflow.run_count,
        "last_run_at": workflow.last_run_at,
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
        "current_revision": (
            {
                "id": revision.id,
                "revision_number": revision.revision_number,
                "change_note": revision.change_note,
                "spec": revision.spec,
                "created_at": revision.created_at,
            }
            if revision
            else None
        ),
        "recent_runs": [
            {
                "run_id": r.id,
                "status": r.status,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "duration_ms": r.duration_ms,
                "conversation_id": r.conversation_id,
                "cost_usd": r.cost_usd,
                "total_tokens": r.total_tokens,
                "error": r.error,
            }
            for r in recent_runs
        ],
    }


# ---------------------------------------------------------------------------
# PATCH — partial spec updates create new revisions
# ---------------------------------------------------------------------------


class WorkflowPatchSpecUpdates(BaseModel):
    """Partial spec updates for PATCH /workflows/{id}.

    Each field is optional. The endpoint applies all set fields to the
    current revision's spec, validates the result, and creates a new
    revision. Metadata-only patches (name/description on the workflow row)
    don't touch the spec and don't create a revision.
    """
    intent: str | None = Field(None, min_length=1, max_length=10000)
    model_override: str | None = None
    golden_examples_add: list[GoldenExample] | None = None
    golden_examples_remove_indices: list[int] | None = None
    reference_document_ids: list[str] | None = None
    house_rules: str | None = None
    output_template_id: str | None = None


class WorkflowPatchRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None, max_length=2000)
    icon: str | None = Field(None, max_length=50)
    spec_updates: WorkflowPatchSpecUpdates | None = None
    change_note: str = Field("", max_length=500)


async def _validate_template_owned_by_tenant(
    template_id: str, tenant_id: str, session,
) -> None:
    """Defense-in-depth: a workflow can only bind templates from its own tenant."""
    from cyrenza.models import ArtifactTemplateRow
    template = await session.get(ArtifactTemplateRow, template_id)
    if not template or template.tenant_id != tenant_id:
        raise HTTPException(
            422, f"Template {template_id!r} not found in this tenant",
        )


async def _validate_reference_documents_owned_by_tenant(
    file_ids: list[str], tenant_id: str, session,
) -> None:
    """Defense-in-depth: reference documents must belong to this tenant
    AND must not be soft-deleted."""
    from cyrenza.models import VaultFileRow
    if not file_ids:
        return
    stmt = (
        select(VaultFileRow.id)
        .where(VaultFileRow.id.in_(file_ids))
        .where(VaultFileRow.tenant_id == tenant_id)
        .where(VaultFileRow.deleted_at.is_(None))
    )
    found_ids = {r[0] for r in (await session.execute(stmt)).all()}
    missing = [fid for fid in file_ids if fid not in found_ids]
    if missing:
        raise HTTPException(
            422,
            f"Reference documents not found in this tenant: {missing[:5]}",
        )


@router.patch("/workflows/{workflow_id}")
async def patch_workflow(
    workflow_id: str,
    body: WorkflowPatchRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Update a workflow's name/description (no new revision) or spec
    (creates a new immutable revision and updates current_revision_id).

    Spec updates are partial — the user can add a single golden example or
    set just the house_rules without resending the whole spec. Metadata
    fields (name, description, icon) update the workflow row directly.
    """
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    metadata_changed = False
    if body.name is not None:
        workflow.name = body.name.strip()
        metadata_changed = True
    if body.description is not None:
        workflow.description = body.description.strip()
        metadata_changed = True
    if body.icon is not None:
        workflow.icon = body.icon
        metadata_changed = True

    new_revision = None
    if body.spec_updates is not None:
        # Load current revision spec
        current = await session.get(
            WorkflowRevisionRow, workflow.current_revision_id,
        )
        if not current:
            raise HTTPException(
                500, "Workflow has no current revision (data corruption)",
            )
        spec_dict = dict(current.spec)

        upd = body.spec_updates

        # Tenant-validate any new template binding before mutating spec
        if upd.output_template_id is not None:
            if upd.output_template_id:  # non-empty string
                await _validate_template_owned_by_tenant(
                    upd.output_template_id, auth.tenant_id, session,
                )
            spec_dict["output_template_id"] = upd.output_template_id or None

        # Tenant-validate reference documents
        if upd.reference_document_ids is not None:
            await _validate_reference_documents_owned_by_tenant(
                upd.reference_document_ids, auth.tenant_id, session,
            )
            spec_dict["reference_document_ids"] = upd.reference_document_ids

        if upd.intent is not None:
            spec_dict["intent"] = upd.intent.strip()

        if upd.model_override is not None:
            spec_dict["model_override"] = upd.model_override or None

        if upd.house_rules is not None:
            spec_dict["house_rules"] = upd.house_rules

        # Golden examples: remove first (so indices match), then add
        if upd.golden_examples_remove_indices:
            current_examples = list(spec_dict.get("golden_examples") or [])
            to_remove = sorted(set(upd.golden_examples_remove_indices), reverse=True)
            for idx in to_remove:
                if 0 <= idx < len(current_examples):
                    current_examples.pop(idx)
            spec_dict["golden_examples"] = current_examples
        if upd.golden_examples_add:
            current_examples = list(spec_dict.get("golden_examples") or [])
            for ex in upd.golden_examples_add:
                current_examples.append(ex.model_dump())
            spec_dict["golden_examples"] = current_examples

        # Validate the new spec via the Pydantic model
        try:
            WorkflowSpec.model_validate(spec_dict)
        # rationale: router-level guard; degrade to typed error response rather than 500
        except Exception as e:
            raise HTTPException(422, f"Invalid spec after patch: {str(e)[:300]}")

        # Determine the next revision number
        max_rev_stmt = (
            select(WorkflowRevisionRow.revision_number)
            .where(WorkflowRevisionRow.workflow_id == workflow_id)
            .order_by(WorkflowRevisionRow.revision_number.desc())
            .limit(1)
        )
        max_rev = (await session.execute(max_rev_stmt)).scalar_one()

        new_revision = WorkflowRevisionRow(
            workflow_id=workflow_id,
            revision_number=max_rev + 1,
            created_by=auth.user_id,
            change_note=body.change_note or "Updated via PATCH",
            spec=spec_dict,
        )
        session.add(new_revision)
        await session.flush()
        workflow.current_revision_id = new_revision.id

    if metadata_changed or new_revision is not None:
        await session.commit()

    if new_revision is not None:
        await log_activity(auth, "workflow.spec_updated", "workflow", workflow_id, {
            "revision_number": new_revision.revision_number,
            "change_note": new_revision.change_note,
        }, db=session)
    elif metadata_changed:
        changed = [f for f in ("name", "description", "icon")
                   if getattr(body, f, None) is not None]
        await log_activity(auth, "workflow.updated", "workflow", workflow_id, {
            "changed_fields": changed,
        }, db=session)

    revision_to_return = new_revision or (
        await session.get(WorkflowRevisionRow, workflow.current_revision_id)
        if workflow.current_revision_id
        else None
    )

    return {
        "workflow_id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "icon": workflow.icon,
        "status": workflow.status,
        "current_revision_id": workflow.current_revision_id,
        "current_revision": (
            {
                "id": revision_to_return.id,
                "revision_number": revision_to_return.revision_number,
                "change_note": revision_to_return.change_note,
                "spec": revision_to_return.spec,
                "created_at": revision_to_return.created_at,
            }
            if revision_to_return
            else None
        ),
    }


@router.delete("/workflows/{workflow_id}", status_code=204)
async def archive_workflow(
    workflow_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Soft-delete a workflow by setting status='archived'. New runs are
    blocked. Already-running runs complete normally."""
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")
    workflow.status = "archived"
    await session.commit()
    await log_activity(auth, "workflow.archived", "workflow", workflow_id, db=session)


# ---------------------------------------------------------------------------
# Run + run history
# ---------------------------------------------------------------------------


class WorkflowRunRequest(BaseModel):
    """Body for POST /v1/workflows/{id}/run.

    All fields optional. If `vault_file_ids` is provided it REPLACES the
    workflow's default input_shape.vault_file_ids for this run. If omitted,
    the workflow's defaults are used. Reference documents from the spec are
    ALWAYS appended (that's the definition of "always consulted").
    """
    message_override: str | None = None
    vault_file_ids: list[str] | None = None
    vault_folder_ids: list[str] | None = None
    inline_files: list[Any] = Field(default_factory=list)
    stream: bool = False  # Sync default for the workflow run path


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(
    workflow_id: str,
    body: WorkflowRunRequest,
    http_request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Execute a saved workflow with new inputs.

    Constructs a synthetic ChatRequest from the workflow's current revision,
    invokes run_pipeline_sync, and records the result as a WorkflowRunRow.
    The knowledge slots are passed through via ChatRequest.workflow_context.

    For Slice 1+2, only sync execution is supported (stream=False default).
    Streaming SSE for the workflow run path is a small follow-up; the
    foundation is in place to add it later.
    """
    from datetime import datetime, timezone
    from cyrenza.models import ChatRequest, WorkflowContext, WorkflowRunRow

    # 1. Load workflow + current revision
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    if workflow.status != "active":
        raise HTTPException(409, "Cannot run an archived workflow")

    if not workflow.current_revision_id:
        raise HTTPException(500, "Workflow has no current revision")

    revision = await session.get(WorkflowRevisionRow, workflow.current_revision_id)
    if not revision:
        raise HTTPException(500, "Current revision not found")

    spec_dict = revision.spec
    try:
        spec = WorkflowSpec.model_validate(spec_dict)
    # rationale: router-level guard; degrade to typed error response rather than 500
    except Exception as e:
        raise HTTPException(
            500, f"Workflow spec is invalid: {str(e)[:300]}",
        )

    # 2. Verify the pinned agent still exists in the registry. We read
    # from app.state instead of get_registry() so the test client (which
    # uses dependency overrides + a per-test registry) works without
    # poking the module-level singleton.
    registry = http_request.app.state.agent_registry
    if registry.get(spec.agent_id) is None:
        raise HTTPException(
            424,
            f"Workflow's pinned agent {spec.agent_id!r} is unavailable; "
            "the agent YAML may have been removed",
        )

    # 3. Resolve effective inputs (per-run overrides + workflow defaults)
    effective_message = (
        body.message_override.strip()
        if body.message_override and body.message_override.strip()
        else spec.intent
    )

    # PR-I2: prompt-injection guard on the override path. The spec.intent
    # was authored by the workflow creator and is treated as trusted; only
    # the user-supplied override needs sanitisation. Defense-in-depth — the
    # run still proceeds; the warning lands in the activity log.
    if body.message_override:
        injection_in_override = detect_injection_attempt(body.message_override)
        sanitized_override = sanitize_user_input(effective_message)
        if sanitized_override != effective_message:
            effective_message = sanitized_override
        if injection_in_override:
            await log_activity(
                auth, "prompt_injection_detected", "workflow_run",
                resource_id=workflow_id,
                details={
                    "preview": body.message_override[:200],
                    "length": len(body.message_override),
                },
                db=session,
            )

    effective_vault_file_ids = (
        body.vault_file_ids
        if body.vault_file_ids is not None
        else list(spec.input_shape.vault_file_ids)
    )
    effective_vault_folder_ids = (
        body.vault_folder_ids
        if body.vault_folder_ids is not None
        else list(spec.input_shape.vault_folder_ids)
    )

    # 4. Create the WorkflowRunRow before kicking off the pipeline so we
    #    can record failures that happen BEFORE a conversation is created
    run_row = WorkflowRunRow(
        tenant_id=auth.tenant_id,
        workflow_id=workflow_id,
        revision_id=revision.id,
        triggered_by=auth.user_id,
        trigger_type="manual",
        status="running",
        started_at=datetime.now(timezone.utc),
        input_params={
            "message": effective_message,
            "vault_file_ids": effective_vault_file_ids,
            "vault_folder_ids": effective_vault_folder_ids,
            "message_override_provided": body.message_override is not None,
        },
    )
    session.add(run_row)
    await session.commit()
    await log_activity(auth, "workflow.run.started", "workflow_run", run_row.id, {
        "workflow_id": workflow_id,
        "revision_id": revision.id,
        "trigger_type": "manual",
    }, db=session)

    # 5. Build the WorkflowContext payload from the spec
    wf_ctx = WorkflowContext(
        workflow_id=workflow.id,
        revision_id=revision.id,
        golden_examples=list(spec.golden_examples),
        reference_document_ids=list(spec.reference_document_ids),
        house_rules=spec.house_rules,
        output_template_id=spec.output_template_id,
    )

    # 6. Construct the synthetic ChatRequest. agent_id is pinned so the
    #    pipeline takes the explicit-agent path and skips routing.
    chat_request = ChatRequest(
        message=effective_message,
        agent_id=spec.agent_id,
        workspace_id=workflow.workspace_id,
        model=spec.model_override,
        stream=False,
        vault_file_ids=effective_vault_file_ids,
        vault_folder_ids=effective_vault_folder_ids,
        inline_files=[],
        workflow_context=wf_ctx,
    )

    # 7. Invoke the pipeline. Any exception is captured into the run row
    #    so the run history shows what failed.
    started_monotonic = datetime.now(timezone.utc)
    try:
        # Resolve redis through FastAPI's dependency overrides if any
        # (the test client overrides this; production gets the real client).
        from cyrenza.db import get_redis as _get_redis
        redis_dep = http_request.app.dependency_overrides.get(_get_redis)
        if redis_dep is not None:
            redis = redis_dep()
        else:
            redis = _get_redis()
        chat_response = await run_pipeline_sync(
            request=chat_request,
            auth=auth,
            registry=registry,
            db=session,
            redis=redis,
        )
        run_row.status = "completed"
        run_row.conversation_id = chat_response.conversation_id
        run_row.output_message_id = chat_response.message_id
        if chat_response.usage:
            run_row.total_tokens = (
                (chat_response.usage.input_tokens or 0)
                + (chat_response.usage.output_tokens or 0)
            )
            # UsageInfo doesn't carry cost_usd today; cost attribution
            # comes from the UsageEventRow billing path. Leave 0.0 here
            # and revisit when the billing pipeline exposes per-run cost.
            run_row.cost_usd = getattr(chat_response.usage, "cost_usd", 0.0) or 0.0
    # rationale: router-level guard; degrade to typed error response rather than 500
    except Exception as e:
        logger.warning(
            "workflow_run_failed",
            workflow_id=workflow_id,
            error=str(e)[:300],
        )
        run_row.status = "failed"
        run_row.error = str(e)[:2000]
    finally:
        completed_at = datetime.now(timezone.utc)
        run_row.completed_at = completed_at
        run_row.duration_ms = (
            (completed_at - started_monotonic).total_seconds() * 1000
        )

    # 8. Bump workflow run counters
    workflow.run_count = (workflow.run_count or 0) + 1
    workflow.last_run_at = completed_at
    await session.commit()

    if run_row.status == "completed":
        await log_activity(auth, "workflow.run.completed", "workflow_run", run_row.id, {
            "workflow_id": workflow_id,
            "duration_ms": run_row.duration_ms,
            "total_tokens": run_row.total_tokens,
        }, db=session)
    else:
        await log_activity(auth, "workflow.run.failed", "workflow_run", run_row.id, {
            "workflow_id": workflow_id,
            "error": (run_row.error or "")[:200],
        }, db=session)

    return {
        "run_id": run_row.id,
        "workflow_id": workflow_id,
        "status": run_row.status,
        "conversation_id": run_row.conversation_id,
        "output_message_id": run_row.output_message_id,
        "started_at": run_row.started_at,
        "completed_at": run_row.completed_at,
        "duration_ms": run_row.duration_ms,
        "total_tokens": run_row.total_tokens,
        "cost_usd": run_row.cost_usd,
        "error": run_row.error,
    }


@router.get("/workflows/{workflow_id}/runs")
async def list_workflow_runs(
    workflow_id: str,
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Paginated run history for a workflow."""
    from cyrenza.models import WorkflowRunRow

    # Verify workflow exists + tenant isolation
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    stmt = (
        select(WorkflowRunRow)
        .where(WorkflowRunRow.workflow_id == workflow_id)
        .where(WorkflowRunRow.tenant_id == auth.tenant_id)
    )
    if status:
        stmt = stmt.where(WorkflowRunRow.status == status)
    stmt = (
        stmt.order_by(WorkflowRunRow.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()

    return {
        "runs": [
            {
                "run_id": r.id,
                "workflow_id": r.workflow_id,
                "revision_id": r.revision_id,
                "status": r.status,
                "trigger_type": r.trigger_type,
                "triggered_by": r.triggered_by,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "duration_ms": r.duration_ms,
                "conversation_id": r.conversation_id,
                "cost_usd": r.cost_usd,
                "total_tokens": r.total_tokens,
                "error": r.error,
            }
            for r in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.get("/workflows/{workflow_id}/runs/{run_id}")
async def get_workflow_run(
    workflow_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Get one run's detail. Includes conversation_id so the frontend can
    show the full chat trace."""
    from cyrenza.models import WorkflowRunRow

    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    run = await session.get(WorkflowRunRow, run_id)
    if (
        not run
        or run.workflow_id != workflow_id
        or run.tenant_id != auth.tenant_id
    ):
        raise HTTPException(404, "Run not found")

    return {
        "run_id": run.id,
        "workflow_id": run.workflow_id,
        "revision_id": run.revision_id,
        "status": run.status,
        "trigger_type": run.trigger_type,
        "triggered_by": run.triggered_by,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "duration_ms": run.duration_ms,
        "conversation_id": run.conversation_id,
        "execution_id": run.execution_id,
        "output_message_id": run.output_message_id,
        "input_params": run.input_params,
        "cost_usd": run.cost_usd,
        "total_tokens": run.total_tokens,
        "error": run.error,
        "created_at": run.created_at,
    }


# ---------------------------------------------------------------------------
# Output edit capture (Slice 4 data pipeline)
# ---------------------------------------------------------------------------


class WorkflowOutputEditRequest(BaseModel):
    """Body for POST /v1/workflows/{id}/runs/{run_id}/edits."""
    message_id: str = Field(..., min_length=1)
    edited_content: str = Field(..., min_length=1, max_length=500000)


@router.post("/workflows/{workflow_id}/runs/{run_id}/edits")
async def record_output_edit(
    workflow_id: str,
    run_id: str,
    body: WorkflowOutputEditRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Record an edit to a workflow run's output message.

    Captures the edit event for Slice 4 analytics (edit-as-feedback) and
    updates the message content in place. No learning logic — just data
    capture.
    """
    from cyrenza.models import WorkflowRunRow, WorkflowOutputEditRow, MessageRow

    # 1. Tenant-isolated load chain
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    run = await session.get(WorkflowRunRow, run_id)
    if not run or run.workflow_id != workflow_id or run.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Run not found")

    # 2. Verify the message belongs to this run's conversation
    msg = await session.get(MessageRow, body.message_id)
    if not msg or msg.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Message not found")
    if run.conversation_id and msg.conversation_id != run.conversation_id:
        raise HTTPException(
            422, "Message does not belong to this run's conversation",
        )

    # 3. Compute diff summary
    original_content = msg.content or ""
    edited_content = body.edited_content
    original_len = len(original_content)
    edited_len = len(edited_content)

    diff_summary = {
        "original_length": original_len,
        "edited_length": edited_len,
        "chars_added": max(0, edited_len - original_len),
        "chars_removed": max(0, original_len - edited_len),
        "net_change": edited_len - original_len,
    }

    # 4. Update the message content
    msg.content = edited_content
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(msg, "content")

    # 5. Record the edit event
    edit_row = WorkflowOutputEditRow(
        tenant_id=auth.tenant_id,
        workflow_id=workflow_id,
        run_id=run_id,
        message_id=body.message_id,
        edited_by=auth.user_id,
        original_length=original_len,
        edited_length=edited_len,
        diff_summary=diff_summary,
    )
    session.add(edit_row)
    await session.commit()

    await log_activity(auth, "workflow.output.edited", "workflow_run", run_id, {
        "workflow_id": workflow_id,
        "message_id": body.message_id,
        "net_change": diff_summary["net_change"],
    }, db=session)

    return {
        "edit_id": edit_row.id,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "message_id": body.message_id,
        "original_length": original_len,
        "edited_length": edited_len,
        "diff_summary": diff_summary,
        "created_at": edit_row.created_at,
    }
