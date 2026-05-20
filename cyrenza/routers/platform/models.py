"""``/v1/platform/models`` — LLM model catalog."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from cyrenza.app_deps import AuthContext, get_current_user
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class Model(BaseModel):
    id: str
    provider: str
    status: str
    is_default: bool


class ModelListResponse(BaseModel):
    models: list[Model]
    total: int
    by_provider: dict[str, int]
    generated_at: str


@router.get("/platform/models", response_model=ModelListResponse)
async def list_models(
    auth: AuthContext = Depends(get_current_user),
) -> ModelListResponse:
    require_platform_admin(auth)
    from cyrenza.llm.registry import MODELS

    models: list[Model] = []
    by_provider: Counter[str] = Counter()
    for model_id, info in MODELS.items():
        provider = getattr(info, "provider", "unknown") or "unknown"
        by_provider[provider] += 1
        status = getattr(info, "status", None) or "active"
        models.append(Model(
            id=model_id,
            provider=provider,
            status=status,
            is_default=False,
        ))
    return ModelListResponse(
        models=models,
        total=len(models),
        by_provider=dict(by_provider),
        generated_at=datetime.now(UTC).isoformat(),
    )


__all__ = ["router"]
