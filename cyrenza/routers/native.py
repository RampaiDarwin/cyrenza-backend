"""Thin native-client contracts; same Assistant, result and evidence services."""
from fastapi import APIRouter, Depends

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.assistant import native
from cyrenza.routers.email import _factory

router = APIRouter(prefix="/assistant/native", tags=["assistant-native"])


@router.post("/contexts", response_model=native.NativeContextOut)
async def bind(body: native.NativeBindIn, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.bind_context(body=body, auth=auth, session_factory=_factory(session))


@router.post("/contexts/{context_id}/resolve", response_model=native.NativeContextOut)
async def resolve(context_id: str, body: native.NativeActorIn, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.inspect_context(identifier=context_id, body=body, auth=auth, session_factory=_factory(session))


@router.post("/contexts/{context_id}/captures", response_model=native.NativeContextOut)
async def capture(context_id: str, body: native.NativeCaptureIn, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.capture_context(identifier=context_id, body=body, auth=auth, session_factory=_factory(session))


@router.post("/contexts/{context_id}/corrections", response_model=native.NativeCorrectionOut)
async def correct(context_id: str, body: native.NativeCorrectionIn, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.correct_captured_table(identifier=context_id, body=body, auth=auth, session_factory=_factory(session))


@router.post("/contexts/{context_id}/edits", response_model=native.NativeEditOut)
async def plan(context_id: str, body: native.NativePlanIn, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.plan_edit(identifier=context_id, body=body, auth=auth, session_factory=_factory(session))


@router.post("/contexts/{context_id}/edits/{edit_id}/begin", response_model=native.NativeEditOut)
async def begin(context_id: str, edit_id: str, body: native.NativeBeginIn,
        auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.begin_edit(identifier=context_id, edit_id=edit_id, body=body, auth=auth, session_factory=_factory(session))


@router.post("/contexts/{context_id}/edits/{edit_id}/readback", response_model=native.NativeEditOut)
async def readback(context_id: str, edit_id: str, body: native.NativeReadbackIn,
        auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    return await native.observe_edit(identifier=context_id, edit_id=edit_id, body=body, auth=auth, session_factory=_factory(session))
