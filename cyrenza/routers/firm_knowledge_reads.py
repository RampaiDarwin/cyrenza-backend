"""User-facing firm-knowledge reads — the read surface over the moat.

The firm-knowledge stack (auto-ingest + ``pov_synthesis``) produces, per
``(tenant, industry, topic)``, the firm's synthesised stance. Those rows
become *live* only after a tenant admin approves them (see
``routers/admin/firm_pov.py``). This router exposes the **live** rows
read-only to any authenticated user in the tenant — firm knowledge is
firm-wide, so everyone in the firm can browse what the firm currently
believes. Drafts and superseded rows never leak here.

Routes:
  * GET /v1/firm-knowledge/povs        — live POVs (filter industry / topic)
  * GET /v1/firm-knowledge/povs/{id}   — one live POV + supporting artifacts
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import ArtifactRow, FirmKnowledgePOVRow

router = APIRouter(tags=["firm_knowledge"])


# ---------------------------------------------------------------------------
# Response shapes
# ---------------------------------------------------------------------------


class POVListItem(BaseModel):
    id: str
    industry: str
    topic: str
    pov_text: str
    confidence: float
    supporting_artifact_count: int
    generated_at: datetime
    approved_at: datetime | None


class SupportingArtifact(BaseModel):
    artifact_id: str
    title: str
    artifact_type: str | None
    format: str | None


class POVDetail(POVListItem):
    supporting_artifacts: list[SupportingArtifact]


def _list_item(row: FirmKnowledgePOVRow) -> POVListItem:
    ids = list(row.supporting_artifact_ids or [])
    return POVListItem(
        id=row.id,
        industry=row.industry,
        topic=row.topic,
        pov_text=row.pov_text,
        confidence=float(row.confidence or 0.0),
        supporting_artifact_count=len(ids),
        generated_at=row.generated_at,
        approved_at=row.approved_at,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/firm-knowledge/povs", response_model=list[POVListItem])
async def list_firm_knowledge_povs(
    industry: str | None = Query(None, max_length=64),
    topic: str | None = Query(None, max_length=128),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """The firm's current approved positions. Only rows with
    ``approved_at IS NOT NULL AND superseded_at IS NULL`` are returned —
    drafts and superseded rows stay admin-only."""
    stmt = (
        select(FirmKnowledgePOVRow)
        .where(
            FirmKnowledgePOVRow.tenant_id == auth.tenant_id,
            FirmKnowledgePOVRow.approved_at.isnot(None),
            FirmKnowledgePOVRow.superseded_at.is_(None),
        )
        .order_by(desc(FirmKnowledgePOVRow.approved_at))
        .limit(limit)
        .offset(offset)
    )
    if industry:
        stmt = stmt.where(FirmKnowledgePOVRow.industry == industry)
    if topic:
        stmt = stmt.where(FirmKnowledgePOVRow.topic == topic)
    rows = list((await session.execute(stmt)).scalars().all())
    return [_list_item(r) for r in rows]


@router.get("/firm-knowledge/povs/{pov_id}", response_model=POVDetail)
async def get_firm_knowledge_pov(
    pov_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """One live POV plus its supporting artifacts resolved to titles, in
    the order the synthesis cited them. 404 if the POV isn't live, so
    drafts / superseded rows never leak to non-admin users."""
    row = (
        await session.execute(
            select(FirmKnowledgePOVRow).where(
                FirmKnowledgePOVRow.id == pov_id,
                FirmKnowledgePOVRow.tenant_id == auth.tenant_id,
                FirmKnowledgePOVRow.approved_at.isnot(None),
                FirmKnowledgePOVRow.superseded_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Firm POV not found")

    ids = list(row.supporting_artifact_ids or [])
    supporting: list[SupportingArtifact] = []
    if ids:
        art_rows = list(
            (
                await session.execute(
                    select(ArtifactRow).where(
                        ArtifactRow.id.in_(ids),
                        ArtifactRow.tenant_id == auth.tenant_id,
                        ArtifactRow.deleted_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        by_id = {a.id: a for a in art_rows}
        # Preserve the synthesis citation order; skip ids the user can no
        # longer see (deleted / cross-tenant).
        for aid in ids:
            a = by_id.get(aid)
            if a is not None:
                supporting.append(
                    SupportingArtifact(
                        artifact_id=a.id,
                        title=a.title,
                        artifact_type=a.artifact_type,
                        format=a.format,
                    )
                )

    return POVDetail(**_list_item(row).model_dump(), supporting_artifacts=supporting)


# ---------------------------------------------------------------------------
# Ask — consult the firm's prior work in natural language
# ---------------------------------------------------------------------------


class AskRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)


class AskResponse(BaseModel):
    # Prose synthesis of the firm's position — requires an LLM; null when
    # synthesis is unavailable, in which case the precedents stand on their own.
    answer: str | None
    precedents: list[SupportingArtifact]


@router.post("/firm-knowledge/ask", response_model=AskResponse)
async def ask_firm_knowledge(
    payload: AskRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Consult the firm's prior work. v1 retrieves precedent documents from the
    firm's own artifacts by keyword (DB-only — no external dependency); the
    grounded prose synthesis is layered on once an LLM is available."""
    terms = [t for t in payload.query.lower().split() if len(t) > 2][:6]
    stmt = select(ArtifactRow).where(
        ArtifactRow.tenant_id == auth.tenant_id,
        ArtifactRow.deleted_at.is_(None),
    )
    if terms:
        stmt = stmt.where(or_(*[func.lower(ArtifactRow.title).like(f"%{t}%") for t in terms]))
    stmt = stmt.order_by(desc(ArtifactRow.created_at)).limit(6)
    rows = list((await session.execute(stmt)).scalars().all())
    precedents = [
        SupportingArtifact(
            artifact_id=a.id,
            title=a.title,
            artifact_type=a.artifact_type,
            format=a.format,
        )
        for a in rows
    ]

    # Ground a colleague-style answer on the precedents' own content via the
    # LLM (fallback across providers). Best-effort: if no document content is
    # readable or no provider is available, the precedents stand on their own.
    snippets: list[str] = []
    for a in rows[:4]:
        try:
            from cyrenza.vault.storage import read_file_bytes

            raw = await read_file_bytes(a.storage_path)
            snippets.append(f"## {a.title}\n{raw.decode('utf-8', errors='ignore')[:2000]}")
        except Exception:  # rationale: a single unreadable doc must not sink the answer
            continue

    answer: str | None = None
    if snippets:
        try:
            from cyrenza.llm.providers import BlockDelta, stream_with_fallback
            from cyrenza.llm.registry import BACKGROUND_MODEL, get_model

            model = get_model(BACKGROUND_MODEL)
            system = (
                "You are a senior colleague at this firm who has read all of its prior work. "
                "Answer the question grounded ONLY in the firm documents provided, plainly and "
                "concisely (2-4 sentences), the way you'd brief a colleague. Write in plain prose "
                "with no markdown, bold, headings, or bullet points. If the documents do not "
                "address it, say so. Never invent."
            )
            user = f"Question: {payload.query}\n\nFirm documents:\n\n" + "\n\n".join(snippets)
            stream, _m, _p = await stream_with_fallback(
                model=model,
                system_prompt=system,
                messages=[{"role": "user", "content": user}],
                tools=None,
                temperature=0.2,
                max_tokens=400,
            )
            parts: list[str] = []
            async for ev in stream:
                if isinstance(ev, BlockDelta) and ev.delta_type == "text_delta":
                    parts.append(ev.text)
            answer = "".join(parts).strip() or None
        except Exception:  # rationale: synthesis is best-effort; precedents stand alone on failure
            answer = None

    return AskResponse(answer=answer, precedents=precedents)
