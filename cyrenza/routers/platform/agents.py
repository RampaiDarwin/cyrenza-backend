"""``/v1/platform/agents`` — agent catalog read-only listing."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from cyrenza.app_deps import AuthContext, get_current_user
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class Agent(BaseModel):
    agent_id: str
    name: str
    description: str
    industry: str
    archetype: str
    is_valid: bool


class AgentListResponse(BaseModel):
    agents: list[Agent]
    total: int
    by_industry: dict[str, int]


@router.get("/platform/agents", response_model=AgentListResponse)
async def list_agents(
    auth: AuthContext = Depends(get_current_user),
) -> AgentListResponse:
    require_platform_admin(auth)
    from cyrenza.agents.registry import get_registry
    registry = get_registry()
    specs = registry.list_all() if hasattr(registry, "list_all") else []

    agents: list[Agent] = []
    by_industry: Counter[str] = Counter()
    for spec in specs:
        ind = getattr(spec, "industry", None) or "unknown"
        by_industry[ind] += 1
        agents.append(Agent(
            agent_id=spec.agent_id,
            name=getattr(spec, "name", spec.agent_id),
            description=getattr(spec, "description", "") or "",
            industry=ind,
            archetype=getattr(spec, "archetype", None) or "unspecified",
            is_valid=True,
        ))
    agents.sort(key=lambda a: (a.industry, a.name))
    return AgentListResponse(
        agents=agents,
        total=len(agents),
        by_industry=dict(by_industry),
    )


__all__ = ["router"]
