"""Chat completions — the core endpoint."""

from fastapi import APIRouter, Depends, Request

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_deps import get_current_user, get_session, get_redis, AuthContext
from cyrenza.app_utils import SSEResponse, validate_workspace_access
from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline

router = APIRouter(tags=["chat"])


@router.post("/chat/completions")
async def chat_completions(
    body: ChatRequest,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    registry: AgentRegistry = request.app.state.agent_registry

    if body.workspace_id:
        await validate_workspace_access(body.workspace_id, auth.tenant_id, session)

    if body.stream:
        generator = run_pipeline(
            request=body,
            auth=auth,
            registry=registry,
            db=session,
            redis=get_redis(),
            http_request=request,
        )

        return SSEResponse(generator)
    else:
        from cyrenza.pipeline.stream import run_pipeline_sync
        result = await run_pipeline_sync(
            request=body,
            auth=auth,
            registry=registry,
            db=session,
            redis=get_redis(),
        )
        return result
