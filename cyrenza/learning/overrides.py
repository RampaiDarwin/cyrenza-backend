"""Live prompt-override loader for the pipeline (Tranche 8 Loop B).

``build_system_prompt`` is called on every chat turn; this module is
the single place that reads ``tenant_prompt_overrides`` rows for a
given tenant + agent. Returns only ``status='live'`` rows and filters
by ``agent_id_pattern`` before returning.

Loaded rows are passed into ``build_system_prompt`` which renders them
under a ``## FIRM-SPECIFIC PREFERENCES`` section so the agent sees the
admin-approved firm conventions at the top of every prompt.
"""

from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import TenantPromptOverrideRow
from cyrenza.pipeline.prompt import _matches_agent

logger = structlog.get_logger(__name__)


async def load_live_overrides_for_agent(
    *, tenant_id: str, agent_id: str, db: AsyncSession,
) -> list[TenantPromptOverrideRow]:
    """Fetch every ``status='live'`` override for this tenant that
    applies to this agent.

    The Python-side ``agent_id_pattern`` match means we can support
    globs (``"legal:*"``) without DB-level regex.
    """
    if not tenant_id:
        return []
    try:
        stmt = (
            select(TenantPromptOverrideRow)
            .where(
                TenantPromptOverrideRow.tenant_id == tenant_id,
                TenantPromptOverrideRow.status == "live",
            )
            .order_by(TenantPromptOverrideRow.confidence.desc())
        )
        rows = list((await db.execute(stmt)).scalars().all())
    # rationale: overrides lookup best-effort; fall back to base prompt on lookup failure
    except Exception as e:
        logger.debug(
            "live_overrides_query_failed",
            tenant_id=tenant_id, error=str(e)[:200],
        )
        return []

    applicable = [
        r for r in rows if _matches_agent(r.agent_id_pattern, agent_id)
    ]
    if applicable:
        # Cap at 10 to keep the prompt bounded. Highest-confidence
        # overrides survive the cap.
        applicable = applicable[:10]
        # Metric — once per prompt build, so cardinality is manageable.
        try:
            from cyrenza.observability.metrics import (
                record_prompt_overrides_active,
            )
            record_prompt_overrides_active(
                tenant_id=tenant_id, count=len(applicable),
            )
        # rationale: overrides lookup best-effort; fall back to base prompt on lookup failure
        except Exception:
            pass
    return applicable
