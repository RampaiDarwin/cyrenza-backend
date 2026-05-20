"""Phase G8 — admin endpoint that promotes a chat turn into a candidate
catalog workflow YAML.

Single endpoint: ``POST /v1/admin/workflows/promote-from-message/{message_id}``.

Workflow:

  1. Customer success / domain expert finds a chat conversation that
     produced a partner-grade deliverable.
  2. They identify the assistant message_id that completed the turn.
  3. They POST to this endpoint with the catalog metadata (workflow_id,
     name, description, practice_area, deliverable_type, jurisdictions).
  4. The endpoint loads the message + its parent conversation, runs the
     inference layer (``cyrenza.workflows.promote_to_catalog``), and
     returns the candidate as YAML text plus a structured inference
     summary (so the human reviewer can see what was auto-extracted).
  5. The reviewer copies the YAML into ``cyrenza/agents/catalog/<vertical>/
     <practice_area>/<workflow_id_tail>.yaml``, edits the procedure block
     and house_rules, runs ``pytest tests/test_catalog_quality_lint.py``,
     and commits.

The endpoint does NOT persist the workflow on its own — the human review
step is the safety gate. A future enhancement could add ``?save=true``
behaviour that writes the candidate to a ``WorkflowPromotionRow`` table
for an in-app review queue.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity
from cyrenza.routers.admin._common import require_admin_role
from cyrenza.workflows.promote_to_catalog import (
    PromotionInputs,
    build_candidate_yaml,
)


router = APIRouter(tags=["admin", "workflow_promotion"])


# ---------------------------------------------------------------------------
# Request / response shapes
# ---------------------------------------------------------------------------


class PromoteFromMessageRequest(BaseModel):
    """Admin-supplied catalog metadata. Inferred fields from the source
    turn live in the response, not the request, so the admin can override
    by re-submitting after seeing the inference output."""

    workflow_id: str = Field(
        ...,
        min_length=1,
        max_length=128,
        # Slug-shaped: ``vertical.practice_area.descriptive-tail``. Pinned
        # to the same id format the seeder + lint enforce.
        pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*\.[a-z][a-z0-9-]*[a-z0-9]$",
    )
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=200, max_length=2_000)
    practice_area: str = Field(
        ..., min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$",
    )
    deliverable_type: str = Field(
        ...,
        pattern=r"^(markup_document|memo|extraction|comparative_analysis|"
                r"draft_agreement|issue_list|impact_assessment|"
                r"application_filing)$",
    )
    jurisdictions: list[str] = Field(
        default_factory=lambda: ["us"], max_length=20,
    )
    estimated_duration_seconds: int | None = Field(None, ge=10, le=3_600)


class InferenceSummary(BaseModel):
    agent_id: str
    backing_industry: str | None
    suggested_vertical: str | None
    procedure_step_count: int
    procedure_text_chars: int
    artifact_format: str | None
    suggested_deliverable_type: str | None
    vault_file_count: int
    vault_folder_count: int
    duration_seconds: int | None
    warnings: list[str]


class PromoteFromMessageResponse(BaseModel):
    """Returned to the admin: the candidate YAML + visibility into what
    was inferred from the source turn."""
    yaml_text: str
    suggested_filepath: str
    inference: InferenceSummary


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/admin/workflows/promote-from-message/{message_id}",
    response_model=PromoteFromMessageResponse,
)
async def promote_from_message(
    message_id: str,
    body: PromoteFromMessageRequest,
    http_request: Request,
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PromoteFromMessageResponse:
    """Inspect the named assistant message + its parent conversation,
    infer a candidate catalog workflow, and return the candidate as
    a YAML blob the admin can review and commit.

    Tenant scoping: enforced by the standard auth path. The message
    must live in the caller's tenant — RLS handles the isolation.
    Cross-tenant promotion is not supported; admin-bypass would be
    required and is intentionally not granted here.

    Auth: tenant admin / owner only.
    """
    require_admin_role(auth)

    from cyrenza.models import ConversationRow, MessageRow

    # Load the message first to discover the conversation + agent.
    msg = await session.get(MessageRow, message_id)
    if msg is None:
        raise HTTPException(404, "Message not found")
    if msg.tenant_id != auth.tenant_id:
        # RLS would normally hide the row, but defensively check tenant
        # match too — the message lookup might leak under a future
        # admin-bypass path.
        raise HTTPException(404, "Message not found")

    conv = await session.get(ConversationRow, msg.conversation_id)
    if conv is None:
        raise HTTPException(
            500, "Source message has no parent conversation",
        )

    # Look up the agent's industry via the lifespan-installed registry on
    # app.state. The promotion endpoint is admin-only and runs at request
    # time; a stale registry would only mean we mis-infer the vertical,
    # which the admin can override in the response YAML before commit.
    agent_industry: str | None = None
    if conv.agent_id:
        try:
            registry = getattr(http_request.app.state, "agent_registry", None)
            if registry is not None:
                agent = registry.get(conv.agent_id)
                if agent is not None:
                    agent_industry = getattr(agent, "industry", None)
        # rationale: best-effort agent industry lookup; never fatal —
        # the candidate YAML still ships with vertical=legal default
        except Exception:  # pragma: no cover
            pass

    inputs = PromotionInputs(
        workflow_id=body.workflow_id,
        name=body.name,
        description=body.description,
        practice_area=body.practice_area,
        deliverable_type=body.deliverable_type,
        jurisdictions=body.jurisdictions,
        estimated_duration_seconds=body.estimated_duration_seconds,
    )

    try:
        yaml_text, inference = await build_candidate_yaml(
            session=session,
            message_id=message_id,
            inputs=inputs,
            agent_industry=agent_industry,
        )
    except ValueError as e:
        raise HTTPException(422, str(e))

    # Suggest where the YAML should land on disk based on the catalog
    # convention. Using the inferred vertical (or legal default) +
    # the admin-supplied practice_area + workflow_id slug tail.
    vertical = inference.suggested_vertical or "legal"
    slug_tail = body.workflow_id.rsplit(".", 1)[-1].replace("-", "_")
    suggested_filepath = (
        f"cyrenza/agents/catalog/{vertical}/{body.practice_area}/"
        f"{slug_tail}.yaml"
    )

    await log_activity(
        auth, "workflow.catalog.promoted_candidate", "message",
        message_id, {
            "workflow_id": body.workflow_id,
            "vertical": vertical,
            "practice_area": body.practice_area,
            "warnings": inference.warnings,
        },
        db=session,
    )

    return PromoteFromMessageResponse(
        yaml_text=yaml_text,
        suggested_filepath=suggested_filepath,
        inference=InferenceSummary(
            agent_id=inference.agent_id,
            backing_industry=inference.backing_industry,
            suggested_vertical=inference.suggested_vertical,
            procedure_step_count=inference.procedure_step_count,
            procedure_text_chars=inference.procedure_text_chars,
            artifact_format=inference.artifact_format,
            suggested_deliverable_type=inference.suggested_deliverable_type,
            vault_file_count=inference.vault_file_count,
            vault_folder_count=inference.vault_folder_count,
            duration_seconds=inference.duration_seconds,
            warnings=inference.warnings,
        ),
    )
