from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse

from app.api.dependencies import get_user_auth_service
from app.schemas import ChangePasswordRequest, ForgotPasswordRequest, RefreshRequest, ResetPasswordRequest
from app.services.user_auth_service import UserAuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/register", status_code=201)
async def register(
    req: Dict[str, Any] = Body(...),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=201, content=service.register(req))


@router.post("/login")
async def login(
    req: Dict[str, Any] = Body(...),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=service.login(req))


@router.post("/refresh")
async def refresh_token(req: RefreshRequest, service: UserAuthService = Depends(get_user_auth_service)):
    return JSONResponse(status_code=200, content=service.refresh(req.refresh_token))


@router.post("/forgot-password", status_code=200)
async def forgot_password(
    req: ForgotPasswordRequest,
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=service.forgot_password(str(req.email)))


@router.post("/reset-password", status_code=200)
async def reset_password(
    req: ResetPasswordRequest,
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=service.reset_password(req.token, req.new_password))


@router.post("/change-password", status_code=200)
async def change_password(
    req: ChangePasswordRequest,
    authorization: Optional[str] = Header(None),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(
        status_code=200,
        content=service.change_password(
            authorization=authorization or "",
            current_password=req.current_password,
            new_password=req.new_password,
        ),
    )


@router.patch("/profile", status_code=200)
async def update_profile(
    req: Dict[str, Any] = Body(...),
    authorization: Optional[str] = Header(None),
    service: UserAuthService = Depends(get_user_auth_service),
):
    return JSONResponse(status_code=200, content=service.update_profile(authorization or "", req))
