from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse

from app.api.dependencies import get_auth_service, get_share_service
from app.schemas import RenameTitleRequest, ShareCreateRequest
from app.services.auth_service import AuthService
from app.services.share_service import ShareService

router = APIRouter(prefix="/api/v1/share", tags=["share"])


@router.post("/create")
async def create_share(
    req: ShareCreateRequest,
    request: Request,
    auth_service: AuthService = Depends(get_auth_service),
    service: ShareService = Depends(get_share_service),
):
    user_id = auth_service.resolve_user(req.google_token)
    frontend_base = str(request.base_url).rstrip("/") + "/#/share"
    payload = service.create_share(
        user_id=user_id,
        folder_name=req.folder_name,
        expires_in_hours=req.expires_in_hours,
        base_public_url=frontend_base,
    )
    return JSONResponse(status_code=200, content=payload)


@router.get("/{share_id}")
async def get_share(
    share_id: str,
    token: str = Query(..., min_length=16, max_length=256),
    sig: str = Query(..., min_length=32, max_length=256),
    service: ShareService = Depends(get_share_service),
):
    payload = service.get_public_share(share_id=share_id, token=token, sig=sig)
    return JSONResponse(status_code=200, content=payload)


@router.delete("/{share_id}")
async def revoke_share(
    share_id: str,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ShareService = Depends(get_share_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    payload = service.revoke_share(user_id=user_id, share_id=share_id)
    return JSONResponse(status_code=200, content=payload)


@router.patch("/{share_id}/rename")
async def rename_share(
    share_id: str,
    req: RenameTitleRequest,
    google_token: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    auth_service: AuthService = Depends(get_auth_service),
    service: ShareService = Depends(get_share_service),
):
    user_id = auth_service.resolve_user_from_auth(google_token=google_token, authorization=authorization)
    payload = service.rename_share(user_id=user_id, share_id=share_id, title=req.title)
    return JSONResponse(status_code=200, content=payload)
