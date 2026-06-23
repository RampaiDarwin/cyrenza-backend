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

from datetime import UTC
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity, require_workspace_member
from cyrenza.models import (
    ConversationRow,
    GoldenExample,
    MessageRow,
    WorkflowInputShape,
    WorkflowRevisionRow,
    WorkflowRow,
    WorkflowSpec,
)
from cyrenza.observability import task_manager as _task_manager
from cyrenza.pipeline.sse_accumulator import accumulate_stream

# Module-level import so tests can patch `cyrenza.routers.workflows.run_pipeline_sync`
from cyrenza.pipeline.stream import run_pipeline, run_pipeline_sync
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


def _build_workflow_spec(
    user_msg: MessageRow,
    assistant_msg: MessageRow,
    conv: ConversationRow,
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
    the assistant message that completed the turn, and persists the result
    as a Workflow + revision 1.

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

    # Workspace membership enforcement — derive from conversation.
    # Saving creates a new workflow asset; require EDITOR.
    await require_workspace_member(
        conv.workspace_id, auth, session, min_role="editor",
    )

    # 2. Find target (user_msg, assistant_msg) pair
    user_msg, assistant_msg = await _find_save_target_messages(
        conversation_id=body.conversation_id,
        tenant_id=auth.tenant_id,
        target_message_id=body.message_id,
        session=session,
    )

    # 3. Build the spec and validate
    spec = _build_workflow_spec(
        user_msg=user_msg,
        assistant_msg=assistant_msg,
        conv=conv,
    )

    # 4. Persist WorkflowRow + revision 1 in one transaction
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
        "forked_from_workflow_id": workflow.forked_from_workflow_id,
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
    source: str = Query("all", pattern=r"^(all|user|platform)$"),
    vertical: str | None = Query(None),
    practice_area: str | None = Query(None),
    deliverable_type: str | None = Query(None),
    jurisdiction: str | None = Query(None),
    search: str | None = Query(None, max_length=200),
    status: str = Query("active"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List workflows the user can run.

    Unified surface for both **user-saved workflows** and **platform-shipped
    catalog procedures** — they're the same domain object (a ``WorkflowRow``
    plus its current revision); the difference is provenance.

    Filters
    -------
    * ``source`` — ``user`` (only the firm's saved workflows), ``platform``
      (only Cyrenza's shipped catalog), ``all`` (both, default)
    * ``workspace_id`` — required when ``source`` includes ``user``;
      optional when ``source=platform``. Acts as the workspace-scope
      filter for user workflows.
    * ``vertical`` / ``practice_area`` / ``deliverable_type`` /
      ``jurisdiction`` — catalog-block filters; only platform entries
      have these populated, so applying them implicitly narrows to
      platform when user workflows wouldn't match.
    * ``search`` — case-insensitive substring on name + description.

    Sort order
    ----------
    User workflows first (most-recently-used at top), then platform
    catalog (vertical → practice_area → name). Reflects the typical
    user mental model: "my saved procedures, then the broader library."
    """
    from sqlalchemy import and_, or_, text

    # Workspace membership check applies when the caller wants user workflows
    # filtered to a specific workspace.
    if source in ("user", "all") and workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )

    # Reading platform-tenant rows requires admin bypass on Postgres
    # (RLS hides them otherwise). No-op on SQLite (test fixture).
    if source in ("platform", "all"):
        bind = await session.connection()
        if bind.dialect.name == "postgresql":
            await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    # Build the source predicate.
    source_predicates = []
    if source in ("user", "all"):
        user_pred = and_(
            WorkflowRow.is_catalog_entry == False,  # noqa: E712
            WorkflowRow.tenant_id == auth.tenant_id,
        )
        if workspace_id:
            user_pred = and_(user_pred, WorkflowRow.workspace_id == workspace_id)
        source_predicates.append(user_pred)
    if source in ("platform", "all"):
        source_predicates.append(WorkflowRow.is_catalog_entry == True)  # noqa: E712

    if not source_predicates:
        # Defensive — Pydantic pattern blocks invalid sources, but be safe.
        return {"workflows": [], "limit": limit, "offset": offset}

    stmt = select(WorkflowRow).where(
        WorkflowRow.status == status,
        or_(*source_predicates) if len(source_predicates) > 1 else source_predicates[0],
    )

    # Catalog-block filters narrow to platform entries naturally — user
    # workflows have NULL on these denormalised columns.
    if vertical:
        stmt = stmt.where(WorkflowRow.catalog_vertical == vertical)
    if practice_area:
        stmt = stmt.where(WorkflowRow.catalog_practice_area == practice_area)
    if deliverable_type:
        stmt = stmt.where(WorkflowRow.catalog_deliverable_type == deliverable_type)

    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(or_(
            WorkflowRow.name.ilike(like),
            WorkflowRow.description.ilike(like),
        ))

    # Sort: user-saved first (most-recent on top), then platform.
    stmt = (
        stmt.order_by(
            WorkflowRow.is_catalog_entry.asc(),  # False before True → user first
            WorkflowRow.last_run_at.desc().nullslast(),
            WorkflowRow.catalog_vertical.asc().nullslast(),
            WorkflowRow.catalog_practice_area.asc().nullslast(),
            WorkflowRow.name.asc(),
        )
        .offset(offset)
        .limit(limit)
    )
    rows = list((await session.execute(stmt)).scalars().all())

    # Hydrate catalog-block fields from the spec for platform entries.
    # Only needed when jurisdiction filter is in play OR FE will display
    # jurisdiction badges on the card; we always include them for shape
    # consistency.
    jurisdictions_by_id: dict[str, list[str]] = {}
    estimated_durations: dict[str, int] = {}
    if any(r.is_catalog_entry for r in rows):
        rev_ids = [r.current_revision_id for r in rows if r.current_revision_id]
        if rev_ids:
            rev_stmt = select(WorkflowRevisionRow).where(
                WorkflowRevisionRow.id.in_(rev_ids),
            )
            for rev in (await session.execute(rev_stmt)).scalars().all():
                try:
                    spec = WorkflowSpec.model_validate(rev.spec)
                # rationale: router path best-effort — outer try in the handler promotes to HTTPException
                except Exception:
                    continue
                if spec.catalog is not None:
                    # Map back to workflow_id via the loop below
                    for r in rows:
                        if r.current_revision_id == rev.id:
                            jurisdictions_by_id[r.id] = spec.catalog.jurisdictions
                            estimated_durations[r.id] = spec.catalog.estimated_duration_seconds
                            break

    # Apply the jurisdiction filter post-hoc (it lives in JSONB).
    if jurisdiction:
        rows = [
            r for r in rows
            if not r.is_catalog_entry  # user workflows: keep
            or jurisdiction in jurisdictions_by_id.get(r.id, [])
        ]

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
                "forked_from_workflow_id": w.forked_from_workflow_id,
                "run_count": w.run_count,
                "last_run_at": w.last_run_at,
                "created_at": w.created_at,
                # Provenance — the unified contract's centerpiece.
                "source": "platform" if w.is_catalog_entry else "user",
                # Catalog metadata — None for user workflows.
                "vertical": w.catalog_vertical,
                "practice_area": w.catalog_practice_area,
                "deliverable_type": w.catalog_deliverable_type,
                "jurisdictions": jurisdictions_by_id.get(w.id, []),
                "estimated_duration_seconds": estimated_durations.get(w.id),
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
    """Get workflow detail: workflow + current revision spec + last 10 runs.

    Works for both user-saved workflows and platform catalog procedures.
    For catalog procedures (``is_catalog_entry=True``), the workflow lives
    in the platform tenant — admin bypass is applied to read across the
    tenant boundary. Recent-runs are still tenant-scoped to the caller,
    so a firm sees ITS OWN run history of the catalog procedure, not
    other firms'.
    """
    from sqlalchemy import text

    from cyrenza.models import WorkflowRunRow

    # Bypass RLS for the workflow lookup since catalog rows live in
    # the platform tenant. Postgres-only; no-op on SQLite test fixture.
    bind = await session.connection()
    if bind.dialect.name == "postgresql":
        await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    workflow = await session.get(WorkflowRow, workflow_id)
    if workflow is None:
        raise HTTPException(404, "Workflow not found")

    # Tenant isolation:
    # * User workflows: must belong to caller's tenant
    # * Catalog procedures: globally readable to authenticated users
    if not workflow.is_catalog_entry and workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    # Workspace membership check applies to user workflows only — catalog
    # procedures live in the platform workspace which the user is not a
    # member of by design.
    if not workflow.is_catalog_entry:
        await require_workspace_member(
            workflow.workspace_id, auth, session, min_role="viewer",
        )

    revision = None
    if workflow.current_revision_id:
        revision = await session.get(WorkflowRevisionRow, workflow.current_revision_id)

    # Recent runs scope to caller's tenant — catalog procedures show only
    # the firm's run history, not other firms'.
    recent_runs_stmt = (
        select(WorkflowRunRow)
        .where(
            WorkflowRunRow.workflow_id == workflow_id,
            WorkflowRunRow.tenant_id == auth.tenant_id,
        )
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
        "forked_from_workflow_id": workflow.forked_from_workflow_id,
        "run_count": workflow.run_count,
        "last_run_at": workflow.last_run_at,
        "created_at": workflow.created_at,
        "updated_at": workflow.updated_at,
        # Provenance
        "source": "platform" if workflow.is_catalog_entry else "user",
        # Catalog metadata — None for user workflows
        "vertical": workflow.catalog_vertical,
        "practice_area": workflow.catalog_practice_area,
        "deliverable_type": workflow.catalog_deliverable_type,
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

    # Workspace membership enforcement.
    await require_workspace_member(
        workflow.workspace_id, auth, session, min_role="editor",
    )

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


# ---------------------------------------------------------------------------
# Revision history — list, view one, restore
# ---------------------------------------------------------------------------
#
# A workflow's spec is versioned: every spec PATCH creates an immutable
# WorkflowRevisionRow. These endpoints surface that history so a user can
# see what changed, when, and by whom — and roll back a bad edit. Restore
# is itself immutable-friendly: it creates a NEW revision whose spec equals
# the chosen old revision, so the audit chain is never rewritten.


async def _load_workflow_for_revision_read(
    workflow_id: str, auth: AuthContext, session,
) -> WorkflowRow:
    """Shared lookup + tenant/membership guard for revision READS.

    Mirrors get_workflow_detail: catalog procedures are globally readable
    (admin-bypass for the cross-tenant row), user workflows are tenant- +
    membership-scoped at viewer level.
    """
    from sqlalchemy import text

    bind = await session.connection()
    if bind.dialect.name == "postgresql":
        await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    workflow = await session.get(WorkflowRow, workflow_id)
    if workflow is None:
        raise HTTPException(404, "Workflow not found")
    if not workflow.is_catalog_entry and workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")
    if not workflow.is_catalog_entry:
        await require_workspace_member(
            workflow.workspace_id, auth, session, min_role="viewer",
        )
    return workflow


async def _resolve_author_emails(
    user_ids: list[str], session,
) -> dict[str, str]:
    """Batch-resolve user_id → email for revision authorship display."""
    from cyrenza.models import UserRow

    unique = [uid for uid in set(user_ids) if uid]
    if not unique:
        return {}
    rows = (await session.execute(
        select(UserRow.id, UserRow.email, UserRow.username)
        .where(UserRow.id.in_(unique))
    )).all()
    return {r.id: (r.email or r.username or r.id) for r in rows}


@router.get("/workflows/{workflow_id}/revisions")
async def list_workflow_revisions(
    workflow_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List every revision of a workflow, newest first.

    Each entry carries the change note, author email, timestamp, and a
    flag marking the current revision. The full spec is omitted from the
    list payload (fetch a single revision for that) to keep it light.
    """
    workflow = await _load_workflow_for_revision_read(
        workflow_id, auth, session,
    )

    revisions = (await session.execute(
        select(WorkflowRevisionRow)
        .where(WorkflowRevisionRow.workflow_id == workflow_id)
        .order_by(WorkflowRevisionRow.revision_number.desc())
    )).scalars().all()

    author_emails = await _resolve_author_emails(
        [r.created_by for r in revisions], session,
    )

    return {
        "workflow_id": workflow_id,
        "current_revision_id": workflow.current_revision_id,
        "revisions": [
            {
                "id": r.id,
                "revision_number": r.revision_number,
                "change_note": r.change_note,
                "created_by": r.created_by,
                "created_by_email": author_emails.get(r.created_by, ""),
                "created_at": r.created_at,
                "is_current": r.id == workflow.current_revision_id,
            }
            for r in revisions
        ],
    }


@router.get("/workflows/{workflow_id}/revisions/{revision_number}")
async def get_workflow_revision(
    workflow_id: str,
    revision_number: int,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Fetch one revision's full spec — used for viewing + diffing."""
    workflow = await _load_workflow_for_revision_read(
        workflow_id, auth, session,
    )

    revision = (await session.execute(
        select(WorkflowRevisionRow).where(
            WorkflowRevisionRow.workflow_id == workflow_id,
            WorkflowRevisionRow.revision_number == revision_number,
        )
    )).scalar_one_or_none()
    if revision is None:
        raise HTTPException(404, f"Revision {revision_number} not found")

    author_emails = await _resolve_author_emails([revision.created_by], session)
    return {
        "id": revision.id,
        "workflow_id": workflow_id,
        "revision_number": revision.revision_number,
        "change_note": revision.change_note,
        "created_by": revision.created_by,
        "created_by_email": author_emails.get(revision.created_by, ""),
        "created_at": revision.created_at,
        "spec": revision.spec,
        "is_current": revision.id == workflow.current_revision_id,
    }


@router.post("/workflows/{workflow_id}/revisions/{revision_number}/restore")
async def restore_workflow_revision(
    workflow_id: str,
    revision_number: int,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Restore a past revision by creating a NEW revision with its spec.

    The immutable chain is preserved — we never mutate or delete old
    revisions. Restoring revision N produces revision (max+1) whose spec
    equals N's, with an auto change-note. Requires editor membership.
    Catalog procedures are read-only and reject restore.
    """
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")
    if workflow.is_catalog_entry:
        raise HTTPException(
            403, "Catalog procedures are read-only — fork to customize",
        )
    await require_workspace_member(
        workflow.workspace_id, auth, session, min_role="editor",
    )

    target = (await session.execute(
        select(WorkflowRevisionRow).where(
            WorkflowRevisionRow.workflow_id == workflow_id,
            WorkflowRevisionRow.revision_number == revision_number,
        )
    )).scalar_one_or_none()
    if target is None:
        raise HTTPException(404, f"Revision {revision_number} not found")

    if target.id == workflow.current_revision_id:
        raise HTTPException(
            409, f"Revision {revision_number} is already the current revision",
        )

    max_rev = (await session.execute(
        select(WorkflowRevisionRow.revision_number)
        .where(WorkflowRevisionRow.workflow_id == workflow_id)
        .order_by(WorkflowRevisionRow.revision_number.desc())
        .limit(1)
    )).scalar_one()

    new_revision = WorkflowRevisionRow(
        workflow_id=workflow_id,
        revision_number=max_rev + 1,
        created_by=auth.user_id,
        change_note=f"Restored from revision {revision_number}",
        spec=dict(target.spec),
    )
    session.add(new_revision)
    await session.flush()
    workflow.current_revision_id = new_revision.id
    await session.commit()

    await log_activity(
        auth, "workflow.revision_restored", "workflow", workflow_id,
        {
            "restored_from": revision_number,
            "new_revision_number": new_revision.revision_number,
        },
        db=session,
    )

    return {
        "workflow_id": workflow_id,
        "current_revision_id": workflow.current_revision_id,
        "current_revision": {
            "id": new_revision.id,
            "revision_number": new_revision.revision_number,
            "change_note": new_revision.change_note,
            "spec": new_revision.spec,
            "created_at": new_revision.created_at,
        },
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

    # Workspace membership enforcement.
    await require_workspace_member(
        workflow.workspace_id, auth, session, min_role="editor",
    )
    workflow.status = "archived"
    await session.commit()
    await log_activity(auth, "workflow.archived", "workflow", workflow_id, db=session)


# ---------------------------------------------------------------------------
# Fork — clone a catalog procedure into the caller's workspace
# ---------------------------------------------------------------------------


class WorkflowForkRequest(BaseModel):
    """Body for POST /v1/workflows/{catalog_id}/fork.

    Clones a platform catalog procedure into the caller's workspace as
    a new user-saved workflow. The fork inherits the catalog spec verbatim
    (procedure, house_rules, golden_examples, agent_id, etc.) and the
    caller can edit it freely afterward via PATCH — those edits do NOT
    affect the canonical catalog procedure or other firms' forks.

    This is the killer feature beyond Harvey: a firm starts with the
    Cyrenza catalog, runs it, edits the outputs, and at some point
    customises the procedure itself to bake in their specific positions.
    Per-firm learning then sharpens the firm's fork — not the global
    catalog.
    """
    workspace_id: str = Field(..., min_length=1)
    name: str | None = Field(
        None, min_length=1, max_length=255,
        description="Override the catalog name; default keeps catalog name",
    )
    description: str | None = Field(None, max_length=2_000)


@router.post("/workflows/{workflow_id}/fork", status_code=201)
async def fork_workflow(
    workflow_id: str,
    body: WorkflowForkRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Clone a catalog procedure into the caller's workspace.

    Only catalog procedures can be forked today; user workflows are
    already in the caller's tenant. Forking your own workflow is a
    no-op — the existing PATCH path covers that.

    The forked workflow is owned by the caller's tenant + workspace,
    has ``is_catalog_entry=False``, retains a pointer to the source
    catalog id via ``forked_from_workflow_id``. ``source_conversation_id``
    remains reserved for save-from-conversation lineage.
    """
    from sqlalchemy import text


    # Read the catalog source under admin bypass (Postgres-only).
    bind = await session.connection()
    if bind.dialect.name == "postgresql":
        await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    source = await session.get(WorkflowRow, workflow_id)
    if source is None:
        raise HTTPException(404, "Workflow not found")
    if not source.is_catalog_entry:
        raise HTTPException(
            400,
            "Only catalog procedures can be forked. User workflows are "
            "already in your tenant — edit them via PATCH.",
        )

    # Caller must be EDITOR in the destination workspace.
    await require_workspace_member(
        body.workspace_id, auth, session, min_role="editor",
    )

    if not source.current_revision_id:
        raise HTTPException(500, "Source catalog procedure has no current revision")
    source_revision = await session.get(
        WorkflowRevisionRow, source.current_revision_id,
    )
    if source_revision is None:
        raise HTTPException(500, "Source catalog procedure revision not found")

    # Build the forked workflow + revision.
    import uuid as _uuid
    fork_id = str(_uuid.uuid4())
    fork = WorkflowRow(
        id=fork_id,
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        created_by=auth.user_id,
        name=(body.name or source.name),
        description=(body.description or source.description),
        icon=source.icon,
        status="active",
        is_catalog_entry=False,
        # Preserve catalog-block denormalisation so the FE can still show
        # the fork's vertical / practice_area / deliverable_type chips.
        catalog_vertical=source.catalog_vertical,
        catalog_practice_area=source.catalog_practice_area,
        catalog_deliverable_type=source.catalog_deliverable_type,
        forked_from_workflow_id=workflow_id,
    )
    session.add(fork)
    await session.flush()

    fork_revision = WorkflowRevisionRow(
        workflow_id=fork_id,
        revision_number=1,
        created_by=auth.user_id,
        change_note=f"Forked from catalog procedure {workflow_id}",
        spec=source_revision.spec,  # Verbatim spec copy
    )
    session.add(fork_revision)
    await session.flush()
    fork.current_revision_id = fork_revision.id
    await session.commit()

    await log_activity(
        auth, "workflow.forked_from_catalog", "workflow", fork_id, {
            "source_workflow_id": workflow_id,
            "workspace_id": body.workspace_id,
        },
        db=session,
    )

    return {
        "workflow_id": fork.id,
        "name": fork.name,
        "description": fork.description,
        "workspace_id": fork.workspace_id,
        "source": "user",
        "forked_from_workflow_id": workflow_id,
        "current_revision_id": fork.current_revision_id,
        "created_at": fork.created_at,
    }


# ---------------------------------------------------------------------------
# Run + run history
# ---------------------------------------------------------------------------


class WorkflowRunRequest(BaseModel):
    """Body for POST /v1/workflows/{id}/run.

    Two run paths share this body shape:

    1. **User workflow** — saved by the firm. ``vault_file_ids`` /
       ``vault_folder_ids`` REPLACE the workflow's defaults if provided,
       else the spec defaults are used. ``workspace_id`` is implicit from
       the workflow row.

    2. **Catalog procedure** — platform-shipped (``is_catalog_entry=True``).
       ``workspace_id`` is REQUIRED (the workflow lives in the platform
       workspace; the run lands in the caller's workspace). ``inputs`` is
       the structured input map keyed by ``catalog.required_inputs[].id``;
       it is validated against the procedure's required-inputs schema before
       the pipeline kicks off.

    Reference documents from the spec are ALWAYS appended (that's the
    definition of "always consulted").
    """
    message_override: str | None = None
    vault_file_ids: list[str] | None = None
    vault_folder_ids: list[str] | None = None
    inline_files: list[Any] = Field(default_factory=list)
    # Phase G — async-default streaming.
    # ``stream=True`` (DEFAULT): the run dispatches to a background task and
    # the endpoint returns 202 immediately with ``run_id`` + ``conversation_id``
    # + ``stream_id``. The FE attaches via the existing chat SSE infrastructure
    # at ``GET /v1/chat/completions/{stream_id}/resume``. Survives client
    # disconnect / reload.
    # ``stream=False``: legacy synchronous JSON-response behavior (caller waits).
    stream: bool = True
    # Catalog-procedure run path:
    workspace_id: str | None = None
    inputs: dict[str, Any] | None = None


# Phase G — Plan-Mode-aware input validation.
# Vault attachments (vault_file, vault_folder) remain hard-required when the
# YAML marks them so — the agent genuinely cannot run a no-shop review without
# the agreement, or a CMA without comparable sales. But text + context_value
# inputs are now treated as OPTIONAL pre-fills regardless of the YAML's
# `required` flag: the Plan Mode clarification phase collects them
# conversationally if missing. This unifies the input-collection UX around
# Plan Mode rather than splitting it between an upfront form and a chat ask.
_HARD_REQUIRED_INPUT_TYPES: frozenset[str] = frozenset({
    "vault_file",
    "vault_folder",
})


def _validate_required_inputs(
    required_inputs: list[Any], supplied: dict[str, Any] | None,
) -> None:
    """Validate the run inputs against a catalog procedure's required-inputs
    schema. Raises HTTPException(422) on any violation. The detail body is
    shaped so the FE can pinpoint which input failed without parsing free
    text.

    Phase G: only ``vault_file`` and ``vault_folder`` inputs whose YAML
    declares ``required: true`` are hard-required. Text and context_value
    inputs are advisory — if missing, Plan Mode collects them via the
    clarification phase before drafting.
    """
    if not required_inputs:
        return  # No schema → nothing to validate
    supplied = supplied or {}
    declared_ids = {ri.id for ri in required_inputs}

    missing: list[str] = []
    type_errors: list[dict[str, str]] = []
    for ri in required_inputs:
        # Only enforce required-ness for vault attachments; text + context_value
        # inputs are collected by Plan Mode if not pre-filled.
        is_hard_required = ri.required and ri.type in _HARD_REQUIRED_INPUT_TYPES
        if is_hard_required and ri.id not in supplied:
            missing.append(ri.id)
            continue
        if ri.id not in supplied or supplied[ri.id] is None:
            continue
        val = supplied[ri.id]
        if ri.type in {"vault_file", "vault_folder", "text"}:
            if not isinstance(val, str) or not val.strip():
                type_errors.append({"id": ri.id, "expected": ri.type})
        elif ri.type == "context_value":
            pass  # any JSON-serialisable value accepted

    unknown = sorted(set(supplied.keys()) - declared_ids)
    if missing or type_errors or unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_run_inputs",
                "missing": missing,
                "type_errors": type_errors,
                "unknown_keys": unknown,
            },
        )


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
    from datetime import datetime

    from sqlalchemy import text

    from cyrenza.models import ChatRequest, WorkflowContext, WorkflowRunRow

    # 1. Load workflow + current revision. Bypass RLS for catalog
    # procedures (platform tenant). Postgres-only; no-op on SQLite.
    bind = await session.connection()
    if bind.dialect.name == "postgresql":
        await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    workflow = await session.get(WorkflowRow, workflow_id)
    if workflow is None:
        raise HTTPException(404, "Workflow not found")

    # Tenant isolation:
    # * User workflows: must belong to caller's tenant
    # * Catalog procedures: globally runnable (workspace_id required)
    if not workflow.is_catalog_entry and workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    # Workspace + role check.
    if workflow.is_catalog_entry:
        # Catalog: caller must specify the workspace they want the run
        # to land in, and have EDITOR role there.
        if not body.workspace_id:
            raise HTTPException(
                422,
                "workspace_id is required when running a catalog procedure",
            )
        run_workspace_id = body.workspace_id
    else:
        run_workspace_id = workflow.workspace_id
    await require_workspace_member(
        run_workspace_id, auth, session, min_role="editor",
    )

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

    # For catalog procedures, validate run inputs against the schema.
    if workflow.is_catalog_entry and spec.catalog is not None:
        _validate_required_inputs(spec.catalog.required_inputs, body.inputs)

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
    context_overlay: dict[str, Any] = {}

    # For catalog procedures, the user supplies inputs by id; map them
    # onto the right ChatRequest slot based on the schema's type field.
    if workflow.is_catalog_entry and spec.catalog is not None and body.inputs:
        for ri in spec.catalog.required_inputs:
            if ri.id not in body.inputs:
                continue
            val = body.inputs[ri.id]
            if val is None:
                continue
            if ri.type == "vault_file" and isinstance(val, str):
                effective_vault_file_ids.append(val)
            elif ri.type == "vault_folder" and isinstance(val, str):
                effective_vault_folder_ids.append(val)
            elif ri.type == "context_value":
                context_overlay[ri.id] = val
            elif ri.type == "text":
                effective_message = (
                    f"{effective_message}\n\n{ri.label}:\n{val}".strip()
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
        started_at=datetime.now(UTC),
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

    # 5. Build the WorkflowContext payload from the spec.
    # For catalog procedures, fold the procedure block ahead of house_rules
    # so the prompt builder places the procedure overlay first.
    house_rules_payload = spec.house_rules
    if workflow.is_catalog_entry and spec.procedure:
        house_rules_payload = (
            f"{spec.procedure}\n\n--- House rules ---\n{spec.house_rules}"
            if spec.house_rules
            else spec.procedure
        )
    wf_ctx = WorkflowContext(
        workflow_id=workflow.id,
        revision_id=revision.id,
        golden_examples=list(spec.golden_examples),
        reference_document_ids=list(spec.reference_document_ids),
        house_rules=house_rules_payload,
        output_template_id=spec.output_template_id,
    )

    # 6. Construct the synthetic ChatRequest. agent_id is pinned so the
    #    pipeline takes the explicit-agent path and skips routing.
    # ``run_workspace_id`` is the CALLER's workspace for catalog procedures,
    # the workflow's own workspace for user workflows. Either way the run,
    # conversation, messages, and artifacts land in the caller's tenant.
    chat_request = ChatRequest(
        message=effective_message,
        agent_id=spec.agent_id,
        workspace_id=run_workspace_id,
        model=spec.model_override,
        stream=bool(body.stream),
        vault_file_ids=effective_vault_file_ids,
        vault_folder_ids=effective_vault_folder_ids,
        inline_files=[],
        context=context_overlay,
        workflow_context=wf_ctx,
    )

    # Resolve redis through FastAPI's dependency overrides if any
    # (the test client overrides this; production gets the real client).
    from cyrenza.db import get_redis as _get_redis
    redis_dep = http_request.app.dependency_overrides.get(_get_redis)
    if redis_dep is not None:
        redis = redis_dep()
    else:
        redis = _get_redis()

    started_monotonic = datetime.now(UTC)

    # ---- 7a. Async-streaming branch (DEFAULT) — 202 + background task ----
    # The endpoint returns immediately with run_id + conversation_id +
    # stream_id. The pipeline runs in a supervised background task that
    # writes SSE frames to Redis via the existing accumulator. The FE
    # attaches via GET /v1/chat/completions/{stream_id}/resume — same SSE
    # infrastructure that backs interactive chat.
    if body.stream:
        import uuid as _uuid

        stream_id = str(_uuid.uuid4())
        # Eagerly create the conversation row so the FE has a stable
        # conversation_id to navigate to before the pipeline starts.
        # Pipeline will populate it with messages + artifacts as it runs.
        from cyrenza.models import ConversationRow as _ConvRow
        from cyrenza.pipeline.context_builder import (
            TITLE_MAX_LEN as _TITLE_MAX_LEN,
        )
        from cyrenza.pipeline.context_builder import (
            _generate_title_fallback as _gen_title_fallback,
        )
        conv = _ConvRow(
            id=str(_uuid.uuid4()),
            tenant_id=auth.tenant_id,
            workspace_id=run_workspace_id,
            user_id=auth.user_id,
            agent_id=spec.agent_id,
            title=_gen_title_fallback(
                effective_message or "", max_len=_TITLE_MAX_LEN,
            ),
        )
        session.add(conv)
        await session.flush()
        chat_request.conversation_id = conv.id
        # Wire conversation onto the run row up-front so /runs/{id}
        # status calls return it from the moment the run is queued.
        run_row.conversation_id = conv.id
        await session.commit()

        # Snapshot the auth context for use inside the background task
        # (the request-scoped object becomes invalid once the response
        # is returned).
        from cyrenza.auth.middleware import AuthContext as _AuthCtx
        auth_snapshot = _AuthCtx(
            user_id=auth.user_id,
            tenant_id=auth.tenant_id,
            email=getattr(auth, "email", "") or "",
            role=getattr(auth, "role", "user") or "user",
            scopes=list(getattr(auth, "scopes", None) or []),
            request_id=getattr(auth, "request_id", "") or "",
        )

        # Capture the values we need post-run (the closure can't rely
        # on the request-scoped session).
        _run_id = run_row.id
        _workflow_id = workflow_id

        async def _run_workflow_in_background() -> None:
            """Drain the pipeline → SSE accumulator pipeline. Frames flow
            to Redis via the accumulator; the FE attaches via the chat
            resume endpoint. Finalize WorkflowRunRow when the run ends.
            """
            import json as _json

            from cyrenza.agents.registry import get_registry as _get_registry
            from cyrenza.db import _session_factory
            from cyrenza.db import get_redis as _gr
            from cyrenza.models import (
                WorkflowRow as _WfRow,
            )
            from cyrenza.models import (
                WorkflowRunRow as _WfRunRow,
            )

            bg_redis = _gr()
            captured_input_tokens = 0
            captured_output_tokens = 0
            captured_message_id: str | None = None
            run_status = "running"
            run_error: str | None = None

            if _session_factory is None:
                logger.error(
                    "workflow_background_no_session_factory",
                    run_id=_run_id, workflow_id=_workflow_id,
                )
                return

            # Flip status from "queued" → "running" so the FE polling the
            # status endpoint sees the run come alive even before the first
            # SSE frame lands. Best-effort: if the write fails the run still
            # works; status simply stays queued until the finally block.
            try:
                async with _session_factory() as _flip_session:
                    rr = await _flip_session.get(_WfRunRow, _run_id)
                    if rr is not None and rr.status == "queued":
                        rr.status = "running"
                        await _flip_session.commit()
            # rationale: status flip best-effort; pipeline still runs regardless
            except Exception:
                pass

            try:
                # Open a dedicated DB session for the pipeline run.
                # The router-scoped session is already closed by the time
                # the background task starts.
                async with _session_factory() as bg_session:
                    pipeline_gen = run_pipeline(
                        request=chat_request,
                        auth=auth_snapshot,
                        registry=_get_registry(),
                        db=bg_session,
                        redis=bg_redis,
                        http_request=None,  # background — no http context
                        stream_id=stream_id,
                    )
                    accumulated = accumulate_stream(
                        pipeline_gen,
                        stream_id=stream_id,
                        redis=bg_redis,
                        tenant_id=auth_snapshot.tenant_id,
                        user_id=auth_snapshot.user_id,
                        conversation_id=conv.id,
                    )
                    # Drain — every yielded frame is already written to Redis
                    # by accumulate_stream. We tap the stream to capture
                    # metadata for the run row finalization.
                    async for frame in accumulated:
                        try:
                            text = frame.decode("utf-8", errors="replace")
                            if "\"id\":" in text and not captured_message_id:
                                for line in text.splitlines():
                                    if line.startswith("data: "):
                                        payload = _json.loads(line[6:])
                                        msg = payload.get("message") or {}
                                        if msg.get("id"):
                                            captured_message_id = msg["id"]
                                            break
                            if "\"input_tokens\"" in text:
                                for line in text.splitlines():
                                    if line.startswith("data: "):
                                        payload = _json.loads(line[6:])
                                        usage = payload.get("usage") or {}
                                        if usage:
                                            captured_input_tokens = (
                                                usage.get("input_tokens") or 0
                                            )
                                            captured_output_tokens = (
                                                usage.get("output_tokens") or 0
                                            )
                        # rationale: SSE inspection is best-effort; failure must not break drain
                        except Exception:
                            pass
                run_status = "completed"
            # rationale: router-level guard for background task; capture into run_row
            except Exception as e:
                logger.warning(
                    "workflow_background_run_failed",
                    workflow_id=_workflow_id,
                    run_id=_run_id,
                    error=str(e)[:300],
                )
                run_status = "failed"
                run_error = str(e)[:2000]
            finally:
                # Open a fresh session for run-row finalization (the
                # router-scoped session is already closed by the time
                # this finally block runs).
                completed_at = datetime.now(UTC)
                try:
                    async with _session_factory() as s:
                        # Trusted system finalizer: a catalog workflow row
                        # lives in the platform tenant, so without admin
                        # bypass the run_count flush below matches 0 rows
                        # under RLS and the whole finalize (incl. run_row
                        # status) silently rolls back. Same root cause as
                        # the sync-path fix; here it was swallowed by the
                        # best-effort except, leaving runs stuck 'running'.
                        _bg_bind = await s.connection()
                        if _bg_bind.dialect.name == "postgresql":
                            await s.execute(text("SET LOCAL app.is_admin = 'true'"))
                        rr = await s.get(_WfRunRow, _run_id)
                        if rr is not None:
                            # Honor a user-issued cancel: if the cancel
                            # endpoint already flipped status to "cancelled"
                            # we don't overwrite it on completion.
                            if rr.status != "cancelled":
                                rr.status = run_status
                            rr.output_message_id = captured_message_id
                            rr.total_tokens = (
                                captured_input_tokens + captured_output_tokens
                            )
                            rr.error = run_error
                            rr.completed_at = completed_at
                            rr.duration_ms = (
                                (completed_at - started_monotonic).total_seconds() * 1000
                            )
                        wf = await s.get(_WfRow, _workflow_id)
                        if wf is not None:
                            wf.run_count = (wf.run_count or 0) + 1
                            wf.last_run_at = completed_at
                        await s.commit()
                # rationale: finalization is best-effort; never raise out of bg task
                except Exception as exc:
                    logger.warning(
                        "workflow_background_finalize_failed",
                        run_id=_run_id, error=str(exc)[:200],
                    )

        # Mark queued (background task will flip to running on first
        # accumulator write).
        run_row.status = "queued"
        await session.commit()

        _task_manager.spawn(
            f"workflow_run.{_run_id}",
            _run_workflow_in_background(),
        )

        return JSONResponse(
            status_code=202,
            content={
                "run_id": _run_id,
                "workflow_id": _workflow_id,
                "conversation_id": conv.id,
                "stream_id": stream_id,
                "status": "queued",
                "started_at": run_row.started_at.isoformat()
                    if run_row.started_at else None,
            },
            headers={
                "x-stream-id": stream_id,
                "x-workflow-run-id": _run_id,
                "x-conversation-id": conv.id,
            },
        )

    # ---- 7b. Synchronous branch — JSON response after pipeline completes ----
    try:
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
        completed_at = datetime.now(UTC)
        run_row.completed_at = completed_at
        run_row.duration_ms = (
            (completed_at - started_monotonic).total_seconds() * 1000
        )

    # 8. Bump workflow run counters
    # 2026-06-14: re-assert admin bypass for catalog runs before this
    # commit. The SET LOCAL from step 1 is transaction-scoped and died at
    # the run_row commit (and again through run_pipeline_sync's own
    # commits), so the catalog `workflow` row (platform tenant) is no
    # longer writable under the caller's RLS context — the ORM flush of
    # this run_count mutation matched 0 rows and raised StaleDataError →
    # 500 AFTER a fully successful pipeline (live-caught: row-16 run
    # completed, then 500; run_row stuck 'running', run_count 0).
    if workflow.is_catalog_entry:
        _bind = await session.connection()
        if _bind.dialect.name == "postgresql":
            await session.execute(text("SET LOCAL app.is_admin = 'true'"))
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

    # Workspace membership enforcement.
    await require_workspace_member(
        workflow.workspace_id, auth, session, min_role="viewer",
    )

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

    # Workspace membership enforcement.
    await require_workspace_member(
        workflow.workspace_id, auth, session, min_role="viewer",
    )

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
# Run lifecycle endpoints — direct lookup by run_id (FE doesn't need to carry
# workflow_id around once the run has been kicked off).
# ---------------------------------------------------------------------------


@router.get("/workflows/runs/{run_id}")
async def get_workflow_run_status(
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Phase G — direct status lookup for an in-flight or completed run.

    Used by the FE to:
      * poll status while waiting for the background task to flip from
        "queued" to "running" / "completed" / "failed" / "cancelled"
      * read the conversation_id to navigate to the chat trace
      * surface error / timing metadata after a run terminates

    Tenant-isolated. Returns 404 if the run doesn't exist or belongs to
    a different tenant.
    """
    from cyrenza.models import WorkflowRunRow

    run = await session.get(WorkflowRunRow, run_id)
    if run is None or run.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Run not found")

    # Workspace membership — a run is scoped to its workflow's workspace;
    # tenant isolation alone would let a non-member read cross-workspace runs.
    workflow = await session.get(WorkflowRow, run.workflow_id)
    if workflow is not None and not workflow.is_catalog_entry:
        await require_workspace_member(
            workflow.workspace_id, auth, session, min_role="viewer",
        )

    return {
        "run_id": run.id,
        "workflow_id": run.workflow_id,
        "conversation_id": run.conversation_id,
        "status": run.status,
        "trigger_type": run.trigger_type,
        "triggered_by": run.triggered_by,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "duration_ms": run.duration_ms,
        "output_message_id": run.output_message_id,
        "total_tokens": run.total_tokens,
        "cost_usd": run.cost_usd,
        "error": run.error,
    }


@router.post("/workflows/runs/{run_id}/cancel")
async def cancel_workflow_run(
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Phase G — soft cancel an in-flight workflow run.

    Sets a Redis flag (``workflow_cancel:{stream_id}``) that the pipeline
    polls between rounds; once observed, the pipeline finalizes the
    current step, persists what it has, and exits. The run row is
    marked ``cancelled``; the conversation remains visible to the user
    with whatever content was produced before the cancel landed.

    Idempotent. Returns 404 for unknown runs; 409 if the run already
    terminated (completed/failed); 200 with the new status otherwise.
    """
    from datetime import datetime

    from cyrenza.db import get_redis
    from cyrenza.models import WorkflowRunRow

    run = await session.get(WorkflowRunRow, run_id)
    if run is None or run.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Run not found")

    # Workspace membership — cancelling is a mutation; require editor on the
    # run's workflow workspace (tenant isolation alone is insufficient).
    workflow = await session.get(WorkflowRow, run.workflow_id)
    if workflow is not None and not workflow.is_catalog_entry:
        await require_workspace_member(
            workflow.workspace_id, auth, session, min_role="editor",
        )
    if run.status in ("completed", "failed", "cancelled"):
        raise HTTPException(
            status_code=409,
            detail=f"Run already in terminal state: {run.status}",
        )

    # Try to derive the stream_id from the conversation. The streaming
    # branch wires conversation_id at run creation; the stream_id was
    # returned in the 202 response and is also persisted in Redis on the
    # accumulator's meta hash. We don't have the stream_id directly on
    # WorkflowRunRow today — the caller passes it via the
    # X-Stream-ID header for now, defaulting to a Redis scan otherwise.
    redis = get_redis()
    # Set a per-run cancel flag the pipeline can pick up regardless of
    # stream_id resolution. The pipeline reads
    # ``workflow_cancel:{stream_id}`` — the run's
    # accumulator metadata key carries the same stream_id.
    if run.conversation_id:
        # Walk the keyspace narrowly: the pipeline checks the per-stream
        # cancel key. Since we don't carry stream_id on the row, set the
        # cancel flag against the conversation_id; the pipeline checks
        # both keys.
        try:
            await redis.set(
                f"workflow_cancel:conv:{run.conversation_id}",
                "1",
                ex=3600,
            )
        # rationale: cancel-flag write best-effort; status flip below is the durable record
        except Exception as exc:
            logger.warning(
                "workflow_cancel_redis_write_failed",
                run_id=run_id,
                error=str(exc)[:200],
            )

    now = datetime.now(UTC)
    run.status = "cancelled"
    run.completed_at = now
    if run.started_at:
        # Handle SQLite's naive-datetime semantics: started_at may be
        # offset-naive on the test DB; normalize before subtracting.
        started = run.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        run.duration_ms = (
            (now - started).total_seconds() * 1000
        )
    await session.commit()

    await log_activity(
        auth, "workflow.run.cancelled", "workflow_run", run.id, {
            "workflow_id": run.workflow_id,
        }, db=session,
    )

    return {
        "run_id": run.id,
        "workflow_id": run.workflow_id,
        "conversation_id": run.conversation_id,
        "status": run.status,
        "completed_at": run.completed_at,
        "duration_ms": run.duration_ms,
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
    from cyrenza.models import MessageRow, WorkflowOutputEditRow, WorkflowRunRow

    # 1. Tenant-isolated load chain
    workflow = await session.get(WorkflowRow, workflow_id)
    if not workflow or workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    # Workspace membership enforcement.
    await require_workspace_member(
        workflow.workspace_id, auth, session, min_role="editor",
    )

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
