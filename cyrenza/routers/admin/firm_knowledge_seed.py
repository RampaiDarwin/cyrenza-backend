"""Phase H.3 (2026-05-16) — historical-seeding admin endpoints.

Lets a tenant admin bulk-seed firm-knowledge from a zip / S3 prefix
/ folder of legacy firm work. The Verification-Before-Denial
guardrail benefits because a tenant who seeded 10 years of memos
can now satisfy "have we worked on a similar matter" without
needing every prior memo to have been re-produced via Cyrenza.

Lifecycle:

  1. ``POST /v1/admin/firm-knowledge/seed`` — create a job + stream
     files (as multipart). Files are uploaded to vault storage with
     a ``_seed_pending`` marker but DO NOT trigger chunking yet.
     Response: ``{job_id, status='awaiting_approval', files_total,
     files_processed, files_failed, error_summary}``.
  2. ``GET /v1/admin/firm-knowledge/seed`` — list jobs for the
     tenant (filter by status).
  3. ``GET /v1/admin/firm-knowledge/seed/{job_id}`` — one job's
     status + counters.
  4. ``POST /v1/admin/firm-knowledge/seed/{job_id}/approve`` —
     admin approval triggers chunking + indexing.
  5. ``POST /v1/admin/firm-knowledge/seed/{job_id}/reject`` —
     admin rejection soft-deletes the staged files.

Discoverability invariant: pre-approval the chunks DO NOT exist in
Weaviate (chunking is gated behind approval), so
``firm_knowledge_search`` returns nothing for the job's content.
Stronger than tagging-then-flipping because there's no window where
chunks exist with the wrong class.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.knowledge.policies import FIRM_KNOWLEDGE_CLASSES, FirmKnowledgeClass
from cyrenza.knowledge.seed_orchestrator import (
    SOURCE_KINDS,
    SeedJobStatus,
    StagedFile,
    approve_seed_job,
    create_seed_job,
    process_seed_job,
    reject_seed_job,
)
from cyrenza.models import FirmKnowledgeSeedJobRow

router = APIRouter(tags=["admin", "firm_knowledge"])


class SeedJobResponse(BaseModel):
    id: str
    tenant_id: str
    workspace_id: str
    created_by: str
    status: str
    firm_knowledge_class: str
    source_kind: str
    source_descriptor: str
    files_total: int
    files_processed: int
    files_failed: int
    reviewed_by: str | None
    reviewed_at: datetime | None
    error_summary: str | None
    note: str | None
    created_at: datetime
    updated_at: datetime


class _NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


def _to_response(row: FirmKnowledgeSeedJobRow) -> SeedJobResponse:
    return SeedJobResponse.model_validate(row, from_attributes=True)


async def _load_job(
    job_id: str, tenant_id: str, session,
) -> FirmKnowledgeSeedJobRow:
    row = await session.get(FirmKnowledgeSeedJobRow, job_id)
    if row is None or row.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Seed job not found")
    return row


# ---------------------------------------------------------------------------
# POST /v1/admin/firm-knowledge/seed
# ---------------------------------------------------------------------------


@router.post(
    "/admin/firm-knowledge/seed",
    response_model=SeedJobResponse,
)
async def create_and_stage_seed_job(
    files: Annotated[list[UploadFile], File(description="One or more files to seed")],
    workspace_id: Annotated[str, Form()],
    source_kind: Annotated[str, Form(description="zip | s3_prefix | folder")],
    source_descriptor: Annotated[
        str, Form(description="Free-form identifier — S3 URI, folder name, etc.")
    ],
    firm_knowledge_class: Annotated[
        str, Form(description="Default firm_knowledge_class for every staged file"),
    ] = FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,
    note: Annotated[str | None, Form()] = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> SeedJobResponse:
    """Create a seed job + stage every uploaded file against it.

    Returns the job in ``awaiting_approval`` status; the admin
    triggers chunking + indexing via the approve endpoint.
    """
    require_admin(auth)
    if source_kind not in SOURCE_KINDS:
        raise HTTPException(
            status_code=400,
            detail=f"source_kind must be one of {sorted(SOURCE_KINDS)}",
        )
    if firm_knowledge_class not in FIRM_KNOWLEDGE_CLASSES:
        raise HTTPException(
            status_code=400,
            detail=(
                "firm_knowledge_class must be one of "
                f"{sorted(FIRM_KNOWLEDGE_CLASSES)}"
            ),
        )
    if not files:
        raise HTTPException(
            status_code=400,
            detail="At least one file is required.",
        )

    job = await create_seed_job(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        created_by=auth.user_id,
        source_kind=source_kind,
        source_descriptor=source_descriptor,
        firm_knowledge_class=firm_knowledge_class,
        note=note,
        session=session,
    )
    await session.commit()

    # Read every uploaded file into memory + hand the list to the
    # orchestrator. The endpoint is admin-only + the cap is 200MB
    # via the standard upload middleware, so loading the batch is
    # OK; a larger-corpus admin can hit the endpoint repeatedly
    # with subset zips.
    staged_files: list[StagedFile] = []
    for uf in files:
        body = await uf.read()
        doc_type = _doc_type_from_filename(uf.filename or "")
        staged_files.append(
            StagedFile(
                filename=uf.filename or "uploaded",
                content_bytes=body,
                doc_type=doc_type,
            )
        )

    updated = await process_seed_job(
        job_id=job.id, files=staged_files, session=session,
    )
    await session.commit()
    return _to_response(updated)


def _doc_type_from_filename(filename: str) -> str:
    """Best-effort mapping from filename → vault doc_type tag.
    Used only when the client didn't tell us; falls back to ``txt``."""
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        return "pdf"
    if lower.endswith(".docx"):
        return "docx"
    if lower.endswith(".xlsx"):
        return "xlsx"
    if lower.endswith(".pptx"):
        return "pptx"
    if lower.endswith(".md") or lower.endswith(".markdown"):
        return "markdown"
    if lower.endswith(".csv"):
        return "csv"
    if lower.endswith(".html") or lower.endswith(".htm"):
        return "html"
    if lower.endswith(".json"):
        return "json"
    return "txt"


# ---------------------------------------------------------------------------
# GET endpoints.
# ---------------------------------------------------------------------------


@router.get(
    "/admin/firm-knowledge/seed",
    response_model=list[SeedJobResponse],
)
async def list_seed_jobs(
    status: str | None = Query(
        None,
        description=(
            "One of pending | processing | awaiting_approval | "
            "approved | rejected | failed. Absent returns all."
        ),
    ),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[SeedJobResponse]:
    require_admin(auth)
    stmt = (
        select(FirmKnowledgeSeedJobRow)
        .where(FirmKnowledgeSeedJobRow.tenant_id == auth.tenant_id)
        .order_by(desc(FirmKnowledgeSeedJobRow.created_at))
        .limit(limit)
    )
    if status:
        stmt = stmt.where(FirmKnowledgeSeedJobRow.status == status)
    rows = list((await session.execute(stmt)).scalars().all())
    return [_to_response(r) for r in rows]


@router.get(
    "/admin/firm-knowledge/seed/{job_id}",
    response_model=SeedJobResponse,
)
async def get_seed_job(
    job_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> SeedJobResponse:
    require_admin(auth)
    row = await _load_job(job_id, auth.tenant_id, session)
    return _to_response(row)


# ---------------------------------------------------------------------------
# POST /approve  +  POST /reject
# ---------------------------------------------------------------------------


@router.post(
    "/admin/firm-knowledge/seed/{job_id}/approve",
    response_model=SeedJobResponse,
)
async def approve_seed_job_endpoint(
    job_id: str,
    body: _NoteIn = _NoteIn(),  # noqa: B008 — read-only optional body (FastAPI default)
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> SeedJobResponse:
    require_admin(auth)
    # Existence + tenant check first so we return 404 (not 400) on
    # a wrong-tenant job_id.
    await _load_job(job_id, auth.tenant_id, session)
    try:
        row = await approve_seed_job(
            job_id=job_id, reviewed_by=auth.user_id,
            session=session, note=body.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await session.commit()
    return _to_response(row)


@router.post(
    "/admin/firm-knowledge/seed/{job_id}/reject",
    response_model=SeedJobResponse,
)
async def reject_seed_job_endpoint(
    job_id: str,
    body: _NoteIn = _NoteIn(),  # noqa: B008 — read-only optional body (FastAPI default)
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> SeedJobResponse:
    require_admin(auth)
    await _load_job(job_id, auth.tenant_id, session)
    try:
        row = await reject_seed_job(
            job_id=job_id, reviewed_by=auth.user_id,
            session=session, note=body.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await session.commit()
    return _to_response(row)
