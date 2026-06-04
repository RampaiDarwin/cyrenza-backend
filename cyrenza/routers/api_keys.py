"""API key management endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.security.api_key_crypto import hash_new_api_key

router = APIRouter(tags=["api_keys"])


@router.post("/api-keys", status_code=201)
async def create_api_key(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    import secrets

    from cyrenza.models import ApiKeyRow

    body = await request.json()
    name = body.get("name", "Untitled Key")
    scopes = body.get("scopes", [])

    raw_key = f"cyrenza_sk_{secrets.token_urlsafe(32)}"
    key_hash, key_hash_algo = hash_new_api_key(raw_key)
    key_prefix = raw_key[:20]

    api_key = ApiKeyRow(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        key_prefix=key_prefix,
        key_hash=key_hash,
        key_hash_algo=key_hash_algo,
        name=name,
        scopes=scopes,
    )
    session.add(api_key)
    await session.commit()

    return {
        "key_id": api_key.id,
        "key": raw_key,
        "key_prefix": key_prefix,
        "name": name,
        "created_at": api_key.created_at,
    }


@router.delete("/api-keys/{key_id}", status_code=204)
async def delete_api_key(
    key_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import ApiKeyRow
    key = await session.get(ApiKeyRow, key_id)
    if not key or key.tenant_id != auth.tenant_id:
        raise HTTPException(404, "API key not found")
    await session.delete(key)
    await session.commit()
