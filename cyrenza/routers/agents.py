"""Agent and model listing endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import AgentInfo

router = APIRouter(tags=["agents"])


@router.get("/models")
async def list_models(
    _: AuthContext = Depends(get_current_user),
):
    """List available LLM models with pricing and capabilities."""
    from cyrenza.llm.registry import MODELS, TIER_DEFAULTS
    return {
        "models": [
            {
                "model_id": key,
                "display_name": info.display_name,
                "provider": info.provider,
                "context_window": info.context_window,
                "max_output_tokens": info.max_output_tokens,
                "input_price_per_m": info.input_price_per_m,
                "output_price_per_m": info.output_price_per_m,
                "supports_tools": info.supports_tools,
                "supports_streaming": info.supports_streaming,
                "supports_thinking": info.supports_thinking,
            }
            for key, info in MODELS.items()
        ],
        "tiers": TIER_DEFAULTS,
    }


async def _resolve_agent_allowlist(
    auth: AuthContext,
    session,
    workspace_id: str | None,
) -> tuple[list[str], list[str]]:
    """Compute (enabled_industries, disabled_agents) for the caller.

    Two-tier filtering:
      * Tenant tier — tenant.enabled_industries +
        tenant.settings.disabled_agents (existing behaviour)
      * Workspace tier — when ``workspace_id`` is provided, the union of
        the tenant's disabled list AND the workspace's
        ``settings.disabled_agents`` JSON list applies. Workspace admins
        can disable specific agents within their workspace beyond the
        tenant-level rules.

    Returns (enabled_industries, effective_disabled_agents). The agent
    registry consumes the second list to filter the agent fleet.
    """
    from cyrenza.models import TenantRow, WorkspaceRow

    tenant = await session.get(TenantRow, auth.tenant_id)
    enabled = tenant.enabled_industries if tenant else []
    tenant_disabled = list(
        (tenant.settings or {}).get("disabled_agents", []) if tenant else []
    )
    if workspace_id:
        ws = await session.get(WorkspaceRow, workspace_id)
        if ws and ws.tenant_id == auth.tenant_id:
            ws_disabled = list((ws.settings or {}).get("disabled_agents", []))
            # Union — both tiers' disable lists apply.
            tenant_disabled = sorted(set(tenant_disabled) | set(ws_disabled))
    return enabled, tenant_disabled


@router.get("/agents", response_model=list[AgentInfo])
async def list_agents(
    request: Request,
    industry: str | None = Query(None),
    workspace_id: str | None = Query(
        None,
        description=(
            "Optional. When provided, the result is filtered by the workspace's "
            "agent allowlist (settings.disabled_agents) in addition to the "
            "tenant-level rules. Caller must be a member of the workspace."
        ),
    ),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.app_utils import require_workspace_member
    registry: AgentRegistry = request.app.state.agent_registry

    # Membership enforcement on workspace-scoped queries.
    if workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )

    enabled, disabled = await _resolve_agent_allowlist(
        auth, session, workspace_id,
    )
    agents = registry.get_for_tenant(enabled, disabled)

    if industry:
        agents = [a for a in agents if a.industry == industry]

    return [
        AgentInfo(
            agent_id=a.agent_id,
            name=a.name,
            description=a.description,
            industry=a.industry,
            archetype=a.archetype,
            tools=[t["tool_id"] for t in a.tools],
            status=a.status,
        )
        for a in agents
    ]


@router.get("/agents/{agent_id}", response_model=AgentInfo)
async def get_agent(
    agent_id: str,
    request: Request,
    workspace_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.app_utils import require_workspace_member
    registry: AgentRegistry = request.app.state.agent_registry

    if workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )

    enabled, disabled = await _resolve_agent_allowlist(
        auth, session, workspace_id,
    )
    allowed_ids = {a.agent_id for a in registry.get_for_tenant(enabled, disabled)}

    if agent_id not in allowed_ids:
        # Same 404 the registry would raise — never leak that the agent
        # exists in some other tenant's enabled industries (or that it
        # exists at all as an internal `_system` reviewer).
        raise HTTPException(404, f"Agent '{agent_id}' not found")

    agent = registry.get(agent_id)
    return AgentInfo(
        agent_id=agent.agent_id,
        name=agent.name,
        description=agent.description,
        industry=agent.industry,
        archetype=agent.archetype,
        tools=[t["tool_id"] for t in agent.tools],
        status=agent.status,
    )
